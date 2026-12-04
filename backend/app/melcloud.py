"""MELCloud Home connection.

This is the only file that knows which library is used for MELCloud. If the library stops
working (the MELCloud Home API is undocumented and has changed before), swap the
implementation here and keep the MelCloud interface unchanged.

Implementations:
  PyMelCloudHome  the pymelcloudhome library (pip install pymelcloudhome)
  FakeMelCloud    simulated heat pump for development and frontend testing,
                  never touches a real device (MELCLOUD_BACKEND=fake)
"""
from __future__ import annotations

import asyncio
import logging
import math
import random
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

from .config import Settings
from .core.models import DeviceSnapshot
from .core.normalize import normalize

log = logging.getLogger("lampo.melcloud")


class MelCloud(Protocol):
    async def start(self) -> None: ...
    async def close(self) -> None: ...
    async def fetch(self) -> list[DeviceSnapshot]: ...
    async def raw(self) -> list[dict[str, Any]]: ...
    async def set_zone_target(self, device_id: str, zone: int, temp: float) -> None: ...
    async def set_tank_target(self, device_id: str, temp: float) -> None: ...
    async def set_forced_hot_water(self, device_id: str, enabled: bool) -> None: ...
    async def set_power(self, device_id: str, on: bool) -> None: ...
    def invalidate_cache(self) -> None: ...


# ---------------------------------------------------------------------------
class PyMelCloudHome:
    """Wrapper around the pymelcloudhome library.

    The library logs in with a headless browser (pyppeteer), so the server needs
    Chrome or Chromium (MELCLOUD_CHROMIUM_PATH, see README).
    """

    # All ATW setting keys known to the library. We always send the whole
    # dictionary: null = "don't change".
    ATW_KEYS = [
        "power", "setTankWaterTemperature", "forcedHotWaterMode",
        "operationModeZone1", "setTemperatureZone1", "setHeatFlowTemperatureZone1", "setCoolFlowTemperatureZone1",
        "operationModeZone2", "setTemperatureZone2", "setHeatFlowTemperatureZone2", "setCoolFlowTemperatureZone2",
    ]

    def __init__(self, settings: Settings):
        self.s = settings
        self._client: Any = None
        self._lock = asyncio.Lock()

    async def start(self) -> None:
        from pymelcloudhome import MelCloudHomeClient  # imported here so the fake works without the library

        _patch_pyppeteer_tempdir()
        kwargs: dict[str, Any] = {"cache_duration_minutes": 1}
        if self.s.melcloud_chromium_path:
            kwargs["chromium_executable_path"] = self.s.melcloud_chromium_path
        self._client = MelCloudHomeClient(**kwargs)
        await self._client.login(self.s.melcloud_email, self.s.melcloud_password)
        log.info("Logged in to MELCloud Home")

    async def close(self) -> None:
        if self._client:
            await self._client.close()
            self._client = None

    async def _ensure(self) -> None:
        if self._client is None:
            await self.start()

    async def _atw_devices(self) -> list[Any]:
        devices = await self._client.list_devices()
        return [d for d in devices if str(getattr(d, "device_type", "")).lower() == "atwunit"]

    async def raw(self) -> list[dict[str, Any]]:
        async with self._lock:
            await self._ensure()
            out = []
            for d in await self._client.list_devices():
                state = await self._client.get_device_state(d.id)
                out.append({"id": d.id, "name": getattr(d, "given_display_name", None),
                            "device_type": getattr(d, "device_type", None), "state": state})
            return out

    async def fetch(self) -> list[DeviceSnapshot]:
        async with self._lock:
            await self._ensure()
            now = datetime.now(timezone.utc)
            snaps = []
            for d in await self._atw_devices():
                state = await self._client.get_device_state(d.id)
                if state is None:
                    continue
                snaps.append(normalize(str(d.id), getattr(d, "given_display_name", None) or "VILP", state, now))
            return snaps

    async def _set(self, device_id: str, **values: Any) -> None:
        payload: dict[str, Any] = {k: None for k in self.ATW_KEYS}
        payload.update(values)
        from pymelcloudhome.errors import ApiError

        async with self._lock:
            await self._ensure()
            try:
                await self._client.set_device_state(device_id, "atwunit", payload)
            except ApiError as e:
                # MELCloud answers a successful PUT with 200 and an empty body, which the
                # library (0.3.x) tries to parse as JSON. 2xx = the command went through.
                if not 200 <= (e.status or 0) < 300:
                    raise
                log.debug("MELCloud acknowledged the command with an empty response (%s)", e.status)
                self.invalidate_cache()   # the library did not get to invalidate its cache

    def invalidate_cache(self) -> None:
        """The next fetch() reads the state from MELCloud instead of the library cache (1 min)."""
        cache = getattr(self._client, "_cache", None)
        if cache is not None:
            cache.invalidate_cache()

    async def set_zone_target(self, device_id: str, zone: int, temp: float) -> None:
        await self._set(device_id, **{f"setTemperatureZone{zone}": temp})

    async def set_tank_target(self, device_id: str, temp: float) -> None:
        await self._set(device_id, setTankWaterTemperature=temp)

    async def set_forced_hot_water(self, device_id: str, enabled: bool) -> None:
        await self._set(device_id, forcedHotWaterMode=enabled)

    async def set_power(self, device_id: str, on: bool) -> None:
        await self._set(device_id, power=on)


def _patch_pyppeteer_tempdir() -> None:
    """Chrome keeps writing to its profile directory for a moment after closing, which makes
    pyppeteer's TemporaryDirectory.cleanup() fail (Windows: PermissionError, Linux: "Directory not
    empty") and the whole login with it. Ignore cleanup errors and remove old leftovers ourselves."""
    import shutil
    import tempfile
    import time
    import importlib
    import types

    # the pyppeteer package's `launcher` attribute is a function, so import the module directly
    launcher = importlib.import_module("pyppeteer.launcher")
    if getattr(launcher.tempfile, "_lampo_patched", False):
        return

    class _TolerantTemporaryDirectory(tempfile.TemporaryDirectory):
        def __init__(self, *args: Any, **kwargs: Any):
            kwargs.setdefault("ignore_cleanup_errors", True)
            super().__init__(*args, **kwargs)

    shim = types.ModuleType("tempfile_lampo")
    shim.__dict__.update(tempfile.__dict__)
    shim.TemporaryDirectory = _TolerantTemporaryDirectory
    shim._lampo_patched = True
    launcher.tempfile = shim

    cutoff = time.time() - 3600
    for p in Path(tempfile.gettempdir()).glob("pyppeteer_chrome_profile_*"):
        try:
            if p.is_dir() and p.stat().st_mtime < cutoff:
                shutil.rmtree(p, ignore_errors=True)
        except OSError:
            pass


# ---------------------------------------------------------------------------
class FakeMelCloud:
    """Simulated heat pump: the room temperature moves towards the set point, hot water cools and heats up."""

    def __init__(self, settings: Settings):
        self.state = {
            "Power": True, "InStandbyMode": False, "OperationMode": "Heating",
            "HasZone2": False,
            "RoomTemperatureZone1": 21.0, "SetTemperatureZone1": 21.5,
            "OperationModeZone1": "HeatRoomTemperature",
            "TankWaterTemperature": 49.0, "SetTankWaterTemperature": 50.0,
            "ForcedHotWaterMode": False, "OutdoorTemperature": -4.0, "ErrorCode": "8000",
        }
        self._t = 0

    async def start(self) -> None:
        log.warning("Using a SIMULATED MELCloud (MELCLOUD_BACKEND=fake)")

    async def close(self) -> None:
        pass

    def invalidate_cache(self) -> None:
        self.cache_invalidations = getattr(self, "cache_invalidations", 0) + 1

    def _step(self) -> None:
        s = self.state
        self._t += 1
        s["OutdoorTemperature"] = round(-5 + 3 * math.sin(self._t / 60), 1)
        room, target = s["RoomTemperatureZone1"], s["SetTemperatureZone1"]
        s["RoomTemperatureZone1"] = round(room + (target - room) * 0.05 + random.uniform(-0.05, 0.05), 2)
        tank, ttarget = s["TankWaterTemperature"], s["SetTankWaterTemperature"]
        heating_water = s["ForcedHotWaterMode"] or tank < ttarget - 5 or s["OperationMode"] == "HotWater" and tank < ttarget
        if random.random() < 0.05:            # a random shower
            tank -= random.uniform(3, 8)
        tank += 0.8 if heating_water else -0.05
        s["TankWaterTemperature"] = round(min(tank, ttarget + 0.5), 1)
        s["OperationMode"] = "HotWater" if heating_water else ("Heating" if s["Power"] else "Stop")
        if s["ForcedHotWaterMode"] and s["TankWaterTemperature"] >= ttarget:
            s["ForcedHotWaterMode"] = False

    async def raw(self) -> list[dict[str, Any]]:
        return [{"id": "fake-1", "name": "Simuloitu VILP", "device_type": "atwunit",
                 "state": {"settings": [{"name": k, "value": str(v)} for k, v in self.state.items()]}}]

    async def fetch(self) -> list[DeviceSnapshot]:
        self._step()
        settings = [{"name": k, "value": str(v)} for k, v in self.state.items()]
        return [normalize("fake-1", "Simuloitu VILP", {"settings": settings})]

    async def set_zone_target(self, device_id: str, zone: int, temp: float) -> None:
        self.state[f"SetTemperatureZone{zone}"] = temp

    async def set_tank_target(self, device_id: str, temp: float) -> None:
        self.state["SetTankWaterTemperature"] = temp

    async def set_forced_hot_water(self, device_id: str, enabled: bool) -> None:
        self.state["ForcedHotWaterMode"] = enabled

    async def set_power(self, device_id: str, on: bool) -> None:
        self.state["Power"] = on


def create_client(settings: Settings) -> MelCloud:
    if settings.melcloud_backend == "fake":
        return FakeMelCloud(settings)
    if settings.melcloud_backend == "pymelcloudhome":
        if not settings.melcloud_email or not settings.melcloud_password:
            raise RuntimeError("MELCLOUD_EMAIL and MELCLOUD_PASSWORD are required")
        return PyMelCloudHome(settings)
    raise RuntimeError(f"Unknown MELCLOUD_BACKEND: {settings.melcloud_backend}")
