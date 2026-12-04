"""Service core: polls MELCloud, stores readings, runs alerts and forwards commands."""
from __future__ import annotations

import asyncio
import logging
from collections import deque
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any, Optional

from .config import Settings
from .core.alerts import AlertEngine, AlertEvent, OwnCommand, Rule
from .core.models import DeviceSnapshot, register_sensor_labels
from .sensors import (MobileAlertsClient, SensorConfig, SensorReading, parse_channel_ref,
                      parse_sensor_config)

if TYPE_CHECKING:   # no runtime dependency -> the service can be tested without MySQL
    from .db import Database
    from .melcloud import MelCloud
    from .notify import Notifier

log = logging.getLogger("lampo.service")


class CommandError(Exception):
    pass


class HeatService:
    def __init__(self, settings: Settings, db: "Database", client: "MelCloud", notifier: "Notifier",
                 sensor_client: Optional[MobileAlertsClient] = None):
        self.s = settings
        # External sensors (WeatherHub). Tests can pass sensor_client directly.
        self.sensor_configs: list[SensorConfig] = parse_sensor_config(settings.mobile_alerts_sensors)
        self.outdoor_ref = parse_channel_ref(settings.outdoor_sensor)
        self.sensor_client = sensor_client or (
            MobileAlertsClient(self.sensor_configs, settings.mobile_alerts_url) if self.sensor_configs else None)
        self.sensors: dict[str, SensorReading] = {}
        self.sensor_error: Optional[str] = None
        self.sensor_max_age = timedelta(minutes=settings.sensor_stale_after_min)
        self._sensor_task: Optional[asyncio.Task] = None
        self._poll_lock = asyncio.Lock()
        register_sensor_labels({k: v for c in self.sensor_configs for k, v in c.metric_labels().items()})
        self.db = db
        self.client = client
        self.notifier = notifier
        self.engine = AlertEngine()
        self.latest: dict[str, DeviceSnapshot] = {}
        self.last_ok: dict[str, datetime] = {}
        self.last_error: Optional[str] = None
        self.last_poll: Optional[datetime] = None
        self._rules: list[Rule] = []
        self._rule_types: dict[int, str] = {}
        self._own: deque[OwnCommand] = deque(maxlen=200)
        self._refresh = asyncio.Event()
        self._task: Optional[asyncio.Task] = None
        self._last_purge: Optional[datetime] = None

    # -- lifecycle ---------------------------------------------------------
    async def start(self) -> None:
        await asyncio.to_thread(self.db.init)
        await self.reload_rules()
        self.engine.restore_active(await asyncio.to_thread(self.db.active_alert_keys))
        for c in await asyncio.to_thread(self.db.recent_commands, 10):
            self._own.append(OwnCommand(c.device_id, c.metric, _parse(c.value),
                                        c.ts.replace(tzinfo=timezone.utc)))
        if self.sensor_client:
            await self.poll_sensors()      # outdoor temperature ready before the first MELCloud fetch
            self._sensor_task = asyncio.create_task(self._sensor_loop(), name="lampo-sensors")
        self._task = asyncio.create_task(self._loop(), name="lampo-poller")

    async def stop(self) -> None:
        for task in (self._task, self._sensor_task):
            if task:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        await self.client.close()

    async def reload_rules(self) -> None:
        rows = await asyncio.to_thread(self.db.rules)
        self._rules = [r.to_rule() for r in rows]
        self._rule_types = {r.id: r.type for r in self._rules}

    def request_refresh(self, delay_s: float = 0) -> None:
        if delay_s:
            asyncio.get_running_loop().call_later(delay_s, self._refresh.set)
        else:
            self._refresh.set()

    # -- polling -----------------------------------------------------------
    async def _loop(self) -> None:
        backoff = self.s.poll_interval_s
        while True:
            ok = await self.poll_once()
            backoff = self.s.poll_interval_s if ok else min(backoff * 2, 600)
            self._refresh.clear()
            try:
                await asyncio.wait_for(self._refresh.wait(), timeout=backoff)
            except asyncio.TimeoutError:
                pass

    async def refresh_now(self) -> bool:
        """User-requested refresh: bypass the library cache and fetch right away.
        Returns True if the MELCloud fetch succeeded."""
        invalidate = getattr(self.client, "invalidate_cache", None)
        if invalidate:
            invalidate()
        if self.sensor_client:
            await self.poll_sensors()
        return await self.poll_once()

    async def poll_once(self) -> bool:
        # A scheduled and a user-requested fetch must not overlap
        async with self._poll_lock:
            return await self._poll_once_locked()

    async def _poll_once_locked(self) -> bool:
        now = datetime.now(timezone.utc)
        self.last_poll = now
        ok = True
        try:
            snaps = await self.client.fetch()
            self.last_error = None
            for snap in snaps:
                await self._handle_snapshot(snap, now)
        except Exception as e:
            ok = False
            self.last_error = f"{type(e).__name__}: {e}"
            log.exception("MELCloud fetch failed")
            # force a new login on the next round
            try:
                await self.client.close()
            except Exception:
                pass

        for device_id, snap in self.latest.items():
            events = self.engine.evaluate_offline(self._rules, device_id, snap.name,
                                                  self.last_ok.get(device_id), now)
            await self._emit(events)

        await self._maybe_purge(now)
        return ok

    # -- external sensors (WeatherHub) --------------------------------------
    async def _sensor_loop(self) -> None:
        while True:
            await asyncio.sleep(self.s.mobile_alerts_interval_s)
            await self.poll_sensors()

    async def poll_sensors(self, now: Optional[datetime] = None) -> bool:
        if not self.sensor_client:
            return False
        now = now or datetime.now(timezone.utc)
        try:
            readings = await self.sensor_client.fetch()
            self.sensor_error = None
        except Exception as e:
            self.sensor_error = f"{type(e).__name__}: {e}"
            log.warning("Sensor fetch failed: %s", self.sensor_error)
            return False
        for r in readings:
            prev = self.sensors.get(r.sensor_id)
            self.sensors[r.sensor_id] = r
            if prev is None or r.ts != prev.ts:
                await asyncio.to_thread(self.db.save_sensor_reading, r)
            # Stale readings are not evaluated (battery empty, sensor out of range)
            curr = {} if r.is_stale(now, self.sensor_max_age) else r.metrics()
            events = self.engine.evaluate(self._rules, f"wh:{r.sensor_id}", r.name,
                                          prev.metrics() if prev else None, curr, now)
            await self._emit(events)
        return True

    def outdoor_temp_from_sensor(self, now: datetime) -> Optional[float]:
        if not self.outdoor_ref:
            return None
        sid, ch = self.outdoor_ref
        r = self.sensors.get(sid)
        if r is None or r.is_stale(now, self.sensor_max_age):
            return None
        return r.values.get(ch)

    async def _handle_snapshot(self, snap: DeviceSnapshot, now: datetime) -> None:
        if self.outdoor_ref:
            # MELCloud does not report the outdoor temperature (always 0); use our own sensor, empty when stale
            snap.outdoor_temp = self.outdoor_temp_from_sensor(now)
        prev = self.latest.get(snap.device_id)
        self.latest[snap.device_id] = snap
        self.last_ok[snap.device_id] = now
        await asyncio.to_thread(self.db.save_reading, snap)
        cutoff = now - self.engine.own_command_window
        own = [c for c in self._own if c.ts >= cutoff]
        events = self.engine.evaluate(self._rules, snap.device_id, snap.name,
                                      prev.metrics() if prev else None, snap.metrics(), now, own)
        await self._emit(events)

    async def _emit(self, events: list[AlertEvent]) -> None:
        for ev in events:
            log.info("Alert %s: %s", ev.kind, ev.message)
            await asyncio.to_thread(self.db.record_event, ev, self._rule_types.get(ev.rule_id, ""))
            if ev.kind == "triggered" or self.s.notify_resolved:
                await self.notifier.send(ev)

    async def _maybe_purge(self, now: datetime) -> None:
        if self._last_purge and now - self._last_purge < timedelta(days=1):
            return
        self._last_purge = now
        n = await asyncio.to_thread(self.db.purge_old_readings, self.s.readings_retention_days)
        if n:
            log.info("Deleted %d old readings", n)

    # -- commands ----------------------------------------------------------
    def _device(self, device_id: str) -> DeviceSnapshot:
        snap = self.latest.get(device_id)
        if snap is None:
            raise CommandError("Tuntematon laite tai dataa ei vielä haettu")
        return snap

    async def _command(self, device_id: str, metric: str, value: Any, client: str, coro_factory) -> None:
        self._device(device_id)
        try:
            await coro_factory()
        except Exception as e:
            await asyncio.to_thread(self.db.log_command, device_id, metric, value, client, False, str(e))
            raise CommandError(f"MELCloud hylkäsi komennon: {e}") from e
        self._own.append(OwnCommand(device_id, metric, value, datetime.now(timezone.utc)))
        await asyncio.to_thread(self.db.log_command, device_id, metric, value, client)
        # MELCloud updates with a delay (typically 30–90 s); fetch the state again shortly
        # and once more in case the cloud had not updated by the first fetch
        self.request_refresh(delay_s=15)
        self.request_refresh(delay_s=45)

    async def set_zone_target(self, device_id: str, zone: int, temp: float, client: str) -> None:
        if not self.s.zone_min <= temp <= self.s.zone_max:
            raise CommandError(f"Lämpötilan pitää olla {self.s.zone_min}–{self.s.zone_max} °C")
        if self._device(device_id).zone(zone) is None:
            raise CommandError(f"Laitteella ei ole vyöhykettä {zone}")
        temp = round(temp * 2) / 2           # MELCloud accepts 0.5 degree steps
        await self._command(device_id, f"zone{zone}.target_temp", temp, client,
                            lambda: self.client.set_zone_target(device_id, zone, temp))

    async def set_tank_target(self, device_id: str, temp: float, client: str) -> None:
        if not self.s.tank_min <= temp <= self.s.tank_max:
            raise CommandError(f"Lämpötilan pitää olla {self.s.tank_min}–{self.s.tank_max} °C")
        temp = round(temp)
        await self._command(device_id, "tank.target", float(temp), client,
                            lambda: self.client.set_tank_target(device_id, temp))

    async def set_forced_hot_water(self, device_id: str, enabled: bool, client: str) -> None:
        await self._command(device_id, "forced_hot_water", enabled, client,
                            lambda: self.client.set_forced_hot_water(device_id, enabled))

    async def set_power(self, device_id: str, on: bool, client: str) -> None:
        if not on and not self.s.allow_power_off:
            raise CommandError("Lämpöpumpun sammuttaminen Lammosta on estetty (ALLOW_POWER_OFF). "
                               "Sammuta tarvittaessa MELCloud-sovelluksesta tai laitteesta.")
        await self._command(device_id, "power", on, client,
                            lambda: self.client.set_power(device_id, on))

    # -- status for the API ------------------------------------------------
    def status(self) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        return {
            "devices": [
                {**snap.to_dict(),
                 "data_age_s": int((now - self.last_ok[d]).total_seconds()) if d in self.last_ok else None}
                for d, snap in self.latest.items()
            ],
            "last_poll": self.last_poll.isoformat() if self.last_poll else None,
            "last_error": self.last_error,
            "sensors": self.sensor_status(now),
            "sensor_error": self.sensor_error,
            "limits": {"zone_min": self.s.zone_min, "zone_max": self.s.zone_max,
                       "tank_min": self.s.tank_min, "tank_max": self.s.tank_max,
                       "allow_power_off": self.s.allow_power_off},
        }


    def sensor_status(self, now: datetime) -> list[dict[str, Any]]:
        out = []
        for cfg in self.sensor_configs:
            r = self.sensors.get(cfg.id)
            if r is None:
                out.append({"id": cfg.id, "name": cfg.name, "ts": None, "last_seen": None,
                            "low_battery": False, "stale": True, "channels": []})
            else:
                out.append(r.to_dict(cfg, now, self.sensor_max_age))
        return out


def _parse(v: str) -> Any:
    if v in ("True", "False"):
        return v == "True"
    try:
        return float(v)
    except ValueError:
        return v
