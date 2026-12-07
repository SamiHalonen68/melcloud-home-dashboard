"""Electricity consumption from Oma Helen (unofficial API, library oma-helen-cli).

Helen publishes meter readings with about a one-day delay, so daily consumption is fetched
in the background every few hours and stored in the energy_daily table. Every fetch re-reads
the last HELEN_FETCH_DAYS days so late and corrected readings are updated.

Last year's comparison: the same range 364 days earlier (52 weeks, so weekdays match). Older
days are back-filled once per process start (HELEN_HISTORY_DAYS), fetching only missing days.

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
# Comparison offset: 52 weeks keeps weekdays aligned (Monday vs. Monday)
YEAR_AGO = timedelta(days=364)
# Longest range asked from Helen in one request during the history back-fill
CHUNK_DAYS = 120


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


def chunks(start: date, end: date, size: int = CHUNK_DAYS) -> list[tuple[date, date]]:
    """[start, end] split into consecutive ranges of at most size days."""
    out = []
    while start <= end:
        stop = min(end, start + timedelta(days=size - 1))
        out.append((start, stop))
        start = stop + timedelta(days=1)
    return out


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
        self._history_done = False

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
            if not self._history_done:
                await self._backfill(start - timedelta(days=1))
            return True

    async def _backfill(self, end: date) -> None:
        """Fetches the missing days of the last HELEN_HISTORY_DAYS once (last year's comparison).
        Days Helen has no reading for (e.g. before the contract) are re-asked at the next start."""
        start = self._today() - timedelta(days=self.s.helen_history_days)
        if start > end:
            self._history_done = True
            return
        have = {d.day for d in await asyncio.to_thread(self.db.energy_days, start, end)}
        missing = [start + timedelta(days=i) for i in range((end - start).days + 1)
                   if start + timedelta(days=i) not in have]
        if not missing:
            self._history_done = True
            return
        stored = 0
        try:
            for a, b in chunks(missing[0], missing[-1]):
                if not any(a <= d <= b for d in missing):
                    continue
                days = await self.client.fetch(a, b)
                await asyncio.to_thread(self.db.save_energy_days, days)
                stored += len(days)
        except Exception as e:
            # Not shown as an error: current data is fine, the back-fill is retried at the next fetch
            log.warning("Helen history back-fill failed: %s: %s", type(e).__name__, e)
            return
        self._history_done = True
        log.info("Helen: back-filled %d history days (%s – %s)", stored, missing[0], missing[-1])

    async def daily(self, days: int) -> dict[str, Any]:
        end = self._today() - timedelta(days=1)
        start = end - timedelta(days=days - 1)
        rows = await asyncio.to_thread(self.db.energy_days, start, end)
        p_start, p_end = start - YEAR_AGO, end - YEAR_AGO
        prev = await asyncio.to_thread(self.db.energy_days, p_start, p_end)
        return {
            "enabled": self.enabled,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "days": [r.to_dict() for r in rows],
            "total_kwh": round(sum(r.kwh for r in rows), 2),
            # The same range 52 weeks earlier; days[i] corresponds to the current day + 364 days
            "previous": {
                "start": p_start.isoformat(),
                "end": p_end.isoformat(),
                "days": [r.to_dict() for r in prev],
                "total_kwh": round(sum(r.kwh for r in prev), 2),
            },
            "last_fetch": self.last_fetch.isoformat() if self.last_fetch else None,
            "last_error": self.last_error,
        }
