"""Electricity consumption (Oma Helen): day parsing, background fetch and storage. No network or MySQL."""
import asyncio
import os
from datetime import date, timedelta
from dataclasses import replace
from types import SimpleNamespace

os.environ.setdefault("SECRET_KEY", "test")
os.environ.setdefault("APP_PASSWORD_HASH", "test")

from app.config import Settings  # noqa: E402
from app.db import Database  # noqa: E402
from app.energy import DailyEnergy, EnergyError, EnergyService, chunks, parse_daily, series_day  # noqa: E402


def test_series_day_handles_utc_local_and_naive_bounds():
    # Helen uses Helsinki midnight; in winter that is 22:00Z on the previous day
    assert series_day("2026-12-01T22:00:00+00:00", "2026-12-02T22:00:00+00:00") == date(2026, 12, 2)
    assert series_day("2026-12-01T22:00:00Z", "2026-12-02T22:00:00Z") == date(2026, 12, 2)
    assert series_day("2026-12-02T00:00:00+02:00", "2026-12-03T00:00:00+02:00") == date(2026, 12, 2)
    assert series_day("2026-12-02T00:00:00", "2026-12-03T00:00:00") == date(2026, 12, 2)
    # summer time (UTC+3) and the DST change day (23 h)
    assert series_day("2026-06-30T21:00:00+00:00", "2026-07-01T21:00:00+00:00") == date(2026, 7, 1)
    assert series_day("2026-03-28T22:00:00+00:00", "2026-03-29T21:00:00+00:00") == date(2026, 3, 29)


def _s(start, stop, kwh, price=None, temp=None):
    return SimpleNamespace(start=start, stop=stop, electricity=kwh,
                           electricity_spot_prices_vat=price, ambient_temperature=temp)


def test_parse_daily_skips_missing_and_uses_absolute_values():
    out = parse_daily([
        _s("2026-12-01T22:00:00+00:00", "2026-12-02T22:00:00+00:00", 41.2345, 8.1, -9.5),
        _s("2026-12-02T22:00:00+00:00", "2026-12-03T22:00:00+00:00", None),
        _s("2026-12-03T22:00:00+00:00", "2026-12-04T22:00:00+00:00", -3.0),
    ])
    assert [(d.day, d.kwh) for d in out] == [(date(2026, 12, 2), 41.234), (date(2026, 12, 4), 3.0)]
    assert out[0].spot_price == 8.1 and out[0].temperature == -9.5


class FakeClient:
    def __init__(self, result):
        self.result = result
        self.calls = []

    async def fetch(self, start, end):
        self.calls.append((start, end))
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def _db(tmp_path):
    db = Database(f"sqlite:///{tmp_path / 'lampo.db'}")
    db.init()
    return db


def test_fetch_saves_window_ending_yesterday_and_updates_existing_days(tmp_path):
    db = _db(tmp_path)
    client = FakeClient([DailyEnergy(date(2026, 12, 2), 40.0), DailyEnergy(date(2026, 12, 1), 38.5, 9.0, -12.0)])
    settings = replace(Settings(), helen_history_days=0)
    svc = EnergyService(settings, db, client, today=lambda: date(2026, 12, 3))

    async def run():
        assert await svc.fetch_now()
        assert client.calls == [(date(2026, 10, 29), date(2026, 12, 2))]    # 35 days, the last one yesterday
        # Helen corrects a reading: the same day is updated, not duplicated
        client.result = [DailyEnergy(date(2026, 12, 2), 42.5)]
        assert await svc.fetch_now()
        data = await svc.daily(30)
        assert data["enabled"] and data["last_error"] is None
        assert (data["start"], data["end"]) == ("2026-11-03", "2026-12-02")
        assert [(d["date"], d["kwh"]) for d in data["days"]] == [("2026-12-01", 38.5), ("2026-12-02", 42.5)]
        assert data["days"][0]["temperature"] == -12.0
        assert data["total_kwh"] == 81.0

    asyncio.run(run())


def test_fetch_errors_are_reported_and_keep_old_data(tmp_path):
    db = _db(tmp_path)
    db.save_energy_days([DailyEnergy(date(2026, 12, 2), 40.0)])
    client = FakeClient(EnergyError("Oma Helenista ei löytynyt voimassa olevaa sähkösopimusta"))
    svc = EnergyService(Settings(), db, client, today=lambda: date(2026, 12, 3))

    async def run():
        assert not await svc.fetch_now()
        assert svc.last_error == "Oma Helenista ei löytynyt voimassa olevaa sähkösopimusta"
        client.result = ConnectionError("verkko poikki")
        assert not await svc.fetch_now()
        assert svc.last_error == "ConnectionError: verkko poikki"
        data = await svc.daily(30)
        assert len(data["days"]) == 1 and data["last_fetch"] is None

    asyncio.run(run())


def test_disabled_without_credentials(tmp_path):
    svc = EnergyService(Settings(), _db(tmp_path))
    assert not svc.enabled

    async def run():
        assert not await svc.fetch_now()
        data = await svc.daily(7)
        assert data["enabled"] is False and data["days"] == []

    asyncio.run(run())


def test_chunks_cover_range_without_overlap():
    assert chunks(date(2026, 1, 1), date(2026, 1, 1), 10) == [(date(2026, 1, 1), date(2026, 1, 1))]
    assert chunks(date(2026, 1, 1), date(2026, 1, 25), 10) == [
        (date(2026, 1, 1), date(2026, 1, 10)), (date(2026, 1, 11), date(2026, 1, 20)),
        (date(2026, 1, 21), date(2026, 1, 25))]
    assert chunks(date(2026, 1, 2), date(2026, 1, 1)) == []


def test_history_backfill_fetches_missing_days_once(tmp_path):
    db = _db(tmp_path)
    today = date(2026, 12, 3)
    # One old day already stored: back-fill starts after it
    db.save_energy_days([DailyEnergy(today - timedelta(days=400), 50.0)])
    client = FakeClient([])
    settings = replace(Settings(), helen_history_days=400)
    svc = EnergyService(settings, db, client, today=lambda: today)

    async def run():
        assert await svc.fetch_now()
        regular = (date(2026, 10, 29), date(2026, 12, 2))
        assert client.calls[0] == regular
        history = client.calls[1:]
        assert history[0][0] == today - timedelta(days=399)
        assert history[-1][1] == date(2026, 10, 28)              # up to the day before the regular window
        assert all((b - a).days < 120 for a, b in history)
        # Done: the next fetch asks only the regular window
        client.calls.clear()
        assert await svc.fetch_now()
        assert client.calls == [regular]

    asyncio.run(run())


def test_backfill_failure_is_retried_but_not_reported(tmp_path):
    db = _db(tmp_path)
    settings = replace(Settings(), helen_history_days=100)

    class FlakyClient(FakeClient):
        async def fetch(self, start, end):
            self.calls.append((start, end))
            if start < date(2026, 10, 1):
                raise ConnectionError("katkos")
            return []

    client = FlakyClient([])
    svc = EnergyService(settings, db, client, today=lambda: date(2026, 12, 3))

    async def run():
        assert await svc.fetch_now() and svc.last_error is None
        assert len(client.calls) == 2
        client.calls.clear()
        assert await svc.fetch_now()
        assert len(client.calls) == 2                            # back-fill tried again

    asyncio.run(run())


def test_daily_includes_same_range_52_weeks_earlier(tmp_path):
    db = _db(tmp_path)
    db.save_energy_days([DailyEnergy(date(2026, 12, 2), 40.0),
                         DailyEnergy(date(2025, 12, 3), 55.5, None, -20.0),    # 364 days earlier, Wednesday
                         DailyEnergy(date(2025, 11, 27), 30.0),
                         DailyEnergy(date(2025, 11, 26), 99.0)])               # outside the range
    svc = EnergyService(Settings(), db, today=lambda: date(2026, 12, 3))

    async def run():
        prev = (await svc.daily(7))["previous"]
        assert (prev["start"], prev["end"]) == ("2025-11-27", "2025-12-03")
        assert [(d["date"], d["kwh"]) for d in prev["days"]] == [("2025-11-27", 30.0), ("2025-12-03", 55.5)]
        assert prev["total_kwh"] == 85.5
        assert date(2025, 12, 3).weekday() == date(2026, 12, 2).weekday()

    asyncio.run(run())
