"""Electricity consumption from Oma Helen (unofficial API, library oma-helen-cli).

Helen publishes meter readings with about a one-day delay, so daily consumption is fetched
in the background every few hours and stored in the energy_daily table. Every fetch re-reads
the last HELEN_FETCH_DAYS days so late and corrected readings are updated.

Login: Oma Helen username and password (HELEN_USERNAME, HELEN_PASSWORD).
The library does not support bank ID authentication.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any, Callable, Optional
from zoneinfo import ZoneInfo

if TYPE_CHECKING:
    from .config import Settings
    from .db import Database

log = logging.getLogger("lampo.energy")

HELSINKI = ZoneInfo("Europe/Helsinki")


class EnergyError(Exception):
    pass


@dataclass
class DailyEnergy:
    day: date
    kwh: float
    spot_price: Optional[float] = None      # day's spot price reported by Helen (unit unverified)
    temperature: Optional[float] = None     # outdoor temperature reported by Helen

    def to_dict(self) -> dict[str, Any]:
        return {"date": self.day.isoformat(), "kwh": self.kwh,
                "spot_price": self.spot_price, "temperature": self.temperature}


def _parse_ts(s: str) -> datetime:
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def series_day(start: str, stop: str) -> date:
    """The day that the interval [start, stop) represents. The interval's midpoint in Helsinki time
    falls on the right day whether Helen gives the bounds in UTC (22:00Z) or as local midnight."""
    a, b = _parse_ts(start), _parse_ts(stop)
    return (a + (b - a) / 2).astimezone(HELSINKI).date()


def parse_daily(series: list[Any]) -> list[DailyEnergy]:
    """series: the library's MeasurementsWithSpotPriceSeries objects (or equivalent)."""
    out = []
    for s in series:
        if s.electricity is None:
            continue        # the day's reading has not arrived yet
        out.append(DailyEnergy(
            day=series_day(s.start, s.stop),
            kwh=round(abs(s.electricity), 3),
            spot_price=s.electricity_spot_prices_vat,
            temperature=s.ambient_temperature,
        ))
    return out


class HelenClient:
    """Wrapper around the synchronous library. The same client keeps the session cookies,
    so not every fetch needs a full re-login."""

    def __init__(self, username: str, password: str):
        self.username = username
        self.password = password
        self._api = None

    def _fetch_sync(self, start: date, end: date) -> list[DailyEnergy]:
        from helenservice.api_client import HelenApiClient   # optional dependency

        api = self._api or HelenApiClient()
        try:
            api.login_and_init(self.username, self.password)
        except TypeError as e:
            # The library fails like this when no active electricity contract is found
            self._api = None
            raise EnergyError("Oma Helenista ei löytynyt voimassa olevaa sähkösopimusta") from e
        except Exception:
            self._api = None
            raise
        self._api = api
        try:
            resp = api.get_daily_measurements_between_dates(start, end)
        finally:
            api.close()
        return parse_daily(resp.series)

    async def fetch(self, start: date, end: date) -> list[DailyEnergy]:
        return await asyncio.to_thread(self._fetch_sync, start, end)


class EnergyService:
    def __init__(self, settings: "Settings", db: "Database",
                 client: Optional[HelenClient] = None,
                 today: Callable[[], date] = lambda: datetime.now(HELSINKI).date()):
        self.s = settings
        self.db = db
        self.client = client or (HelenClient(settings.helen_username, settings.helen_password)
                                 if settings.helen_username and settings.helen_password else None)
        self._today = today
        self.last_fetch: Optional[datetime] = None
        self.last_error: Optional[str] = None
        self._task: Optional[asyncio.Task] = None
        self._lock = asyncio.Lock()

    @property
    def enabled(self) -> bool:
        return self.client is not None

    async def start(self) -> None:
        if self.enabled:
            self._task = asyncio.create_task(self._loop(), name="lampo-energy")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def _loop(self) -> None:
        while True:
            ok = await self.fetch_now()
            # On failure retry in an hour; don't hammer Helen
            await asyncio.sleep(self.s.helen_interval_h * 3600 if ok else 3600)

    async def fetch_now(self) -> bool:
        if not self.client:
            return False
        async with self._lock:
            end = self._today() - timedelta(days=1)          # the latest possible day is yesterday
            start = end - timedelta(days=self.s.helen_fetch_days - 1)
            try:
                days = await self.client.fetch(start, end)
            except Exception as e:
                self.last_error = str(e) if isinstance(e, EnergyError) else f"{type(e).__name__}: {e}"
                log.warning("Helen fetch failed: %s", self.last_error)
                return False
            await asyncio.to_thread(self.db.save_energy_days, days)
            self.last_fetch = datetime.now(timezone.utc)
            self.last_error = None
            log.info("Helen: stored consumption for %d days (%s – %s)", len(days), start, end)
            return True

    async def daily(self, days: int) -> dict[str, Any]:
        end = self._today() - timedelta(days=1)
        start = end - timedelta(days=days - 1)
        rows = await asyncio.to_thread(self.db.energy_days, start, end)
        return {
            "enabled": self.enabled,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "days": [r.to_dict() for r in rows],
            "total_kwh": round(sum(r.kwh for r in rows), 2),
            "last_fetch": self.last_fetch.isoformat() if self.last_fetch else None,
            "last_error": self.last_error,
        }
