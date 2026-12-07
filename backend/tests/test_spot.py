"""Spot prices: ENTSO-E/Elering parsing, background fetch, storage and the API shape. No network or MySQL."""
import asyncio
import json
import os
from datetime import date, datetime, timedelta, timezone

os.environ.setdefault("SECRET_KEY", "test")
os.environ.setdefault("APP_PASSWORD_HASH", "test")

import pytest  # noqa: E402

from app.config import Settings  # noqa: E402
from app.db import Database  # noqa: E402
from app.spot import (EleringClient, EntsoeClient, FallbackClient, SpotError, SpotPrice, SpotService,  # noqa: E402
                      consumer_price, create_spot_client, local_midnight, parse_elering, parse_entsoe)

UTC = timezone.utc

ENTSOE_DOC = """<?xml version="1.0" encoding="UTF-8"?>
<Publication_MarketDocument xmlns="urn:iec62325.351:tc57wg16:451-3:publicationdocument:7:3">
  <TimeSeries>
    <Period>
      <timeInterval><start>2026-12-06T23:00Z</start><end>2026-12-07T00:00Z</end></timeInterval>
      <resolution>PT15M</resolution>
      <Point><position>1</position><price.amount>10.5</price.amount></Point>
      <Point><position>2</position><price.amount>12</price.amount></Point>
      <Point><position>4</position><price.amount>-1.25</price.amount></Point>
    </Period>
  </TimeSeries>
</Publication_MarketDocument>"""

ENTSOE_NO_DATA = """<?xml version="1.0" encoding="UTF-8"?>
<Acknowledgement_MarketDocument xmlns="urn:iec62325.351:tc57wg16:451-1:acknowledgementdocument:7:0">
  <Reason><code>999</code><text>No matching data found for Data item Day-ahead Prices</text></Reason>
</Acknowledgement_MarketDocument>"""

ENTSOE_BAD_TOKEN = ENTSOE_NO_DATA.replace("999", "401").replace(
    "No matching data found for Data item Day-ahead Prices", "Unauthorized. Missing or invalid security token")


def test_parse_entsoe_fills_left_out_positions():
    out = parse_entsoe(ENTSOE_DOC)
    t0 = datetime(2026, 12, 6, 23, 0, tzinfo=UTC)
    assert [(p.ts, p.minutes, p.eur_mwh) for p in out] == [
        (t0, 15, 10.5), (t0 + timedelta(minutes=15), 15, 12.0),
        (t0 + timedelta(minutes=30), 15, 12.0),      # position 3 left out = same as position 2
        (t0 + timedelta(minutes=45), 15, -1.25)]


def test_parse_entsoe_acknowledgements():
    assert parse_entsoe(ENTSOE_NO_DATA) == []
    with pytest.raises(SpotError, match="invalid security token"):
        parse_entsoe(ENTSOE_BAD_TOKEN)


def test_entsoe_client_builds_request_and_hides_token_in_errors():
    import io
    import urllib.error
    urls = []

    def get(url):
        urls.append(url)
        if len(urls) == 2:
            raise urllib.error.HTTPError(url, 401, "Unauthorized", {}, io.BytesIO(ENTSOE_BAD_TOKEN.encode()))
        return ENTSOE_DOC.encode()

    c = EntsoeClient("secret-token", get=get)
    start, end = local_midnight(date(2026, 12, 6)), local_midnight(date(2026, 12, 9))
    assert len(asyncio.run(c.fetch(start, end))) == 4
    assert "periodStart=202612052200" in urls[0] and "periodEnd=202612082200" in urls[0]
    assert "in_Domain=10YFI-1--------U" in urls[0] and "documentType=A44" in urls[0]
    with pytest.raises(SpotError) as e:
        asyncio.run(c.fetch(start, end))
    assert "401" in str(e.value) and "secret-token" not in str(e.value)


def test_parse_elering_infers_resolution():
    t = int(datetime(2026, 12, 6, 22, 0, tzinfo=UTC).timestamp())
    data = {"success": True, "data": {"fi": [{"timestamp": t + 900, "price": 20.0},
                                             {"timestamp": t, "price": 10.0}],
                                      "ee": [{"timestamp": t, "price": 99.0}]}}
    out = parse_elering(data)
    assert [(p.ts.isoformat(), p.minutes, p.eur_mwh) for p in out] == [
        ("2026-12-06T22:00:00+00:00", 15, 10.0), ("2026-12-06T22:15:00+00:00", 15, 20.0)]
    assert parse_elering({"success": True, "data": {"fi": []}}) == []
    with pytest.raises(SpotError):
        parse_elering({"success": False, "messages": ["bad"]})


def test_elering_client_request():
    urls = []
    c = EleringClient(get=lambda u: urls.append(u) or json.dumps({"success": True, "data": {"fi": []}}).encode())
    asyncio.run(c.fetch(local_midnight(date(2026, 12, 6)), local_midnight(date(2026, 12, 7))))
    assert "start=2026-12-05T22%3A00%3A00.000Z" in urls[0] and "end=2026-12-06T21%3A59%3A59.000Z" in urls[0]


def test_consumer_price_vat_only_on_positive():
    assert consumer_price(100.0, 25.5) == 12.55
    assert consumer_price(-20.0, 25.5) == -2.0
    assert consumer_price(0.0, 25.5) == 0.0


def test_source_selection_with_fallback_order():
    def order(source, token):
        c = create_spot_client(Settings(spot_source=source, entsoe_token=token))
        return None if c is None else [x.name for x in c.clients]

    assert order("auto", "") == ["elering"]
    assert order("auto", "x") == ["entsoe", "elering"]
    assert order("entsoe", "x") == ["entsoe", "elering"]
    assert order("entsoe", "") == ["elering"]          # no token: ENTSO-E is impossible
    assert order("elering", "x") == ["elering", "entsoe"]
    assert order("off", "x") is None
    assert order("nonsense", "x") is None


class NamedFake:
    def __init__(self, name, result):
        self.name, self.result, self.calls = name, result, 0

    async def fetch(self, start, end):
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def test_fallback_used_when_primary_fails(tmp_path):
    db = _db(tmp_path)
    now = datetime(2026, 12, 7, 10, 0, tzinfo=UTC)
    primary = NamedFake("entsoe", SpotError("ENTSO-E HTTP 503: down"))
    backup = NamedFake("elering", _day(date(2026, 12, 7)))
    client = FallbackClient([primary, backup])
    svc = SpotService(Settings(), db, client, now=lambda: now)

    async def run():
        assert await svc.fetch_now()
        data = await svc.prices(1)
        assert data["source"] == "elering" and data["fallback_reason"] == "ENTSO-E HTTP 503: down"
        assert data["last_error"] is None and len(data["days"][0]["prices"]) == 96

        # primary recovers: back to it, no fallback reason; "no data yet" is not a failure
        primary.result = []
        assert await svc.fetch_now()
        assert backup.calls == 1
        data = await svc.prices(1)
        assert data["source"] == "entsoe" and data["fallback_reason"] is None

        # both fail: both errors reported, old data kept
        primary.result = SpotError("ENTSO-E HTTP 503: down")
        backup.result = ConnectionError("no route")
        assert not await svc.fetch_now()
        assert svc.last_error == "ENTSO-E HTTP 503: down / ConnectionError: no route"
        assert len((await svc.prices(1))["days"]) == 1

    asyncio.run(run())


def _day(d: date, price_of=lambda i: float(i), minutes=15):
    start, end = local_midnight(d), local_midnight(d + timedelta(days=1))
    n = int((end - start).total_seconds() // (minutes * 60))
    return [SpotPrice(start + timedelta(minutes=minutes * i), minutes, price_of(i)) for i in range(n)]


class FakeClient:
    name = "fake"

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


def test_fetch_and_prices_grouped_by_finnish_day(tmp_path):
    db = _db(tmp_path)
    today = date(2026, 12, 7)
    now = datetime(2026, 12, 7, 10, 20, tzinfo=UTC)          # 12:20 in Helsinki
    # yesterday + today complete, tomorrow not yet published; plus one period outside the window
    client = FakeClient(_day(today - timedelta(days=1)) + _day(today)
                        + [SpotPrice(local_midnight(today + timedelta(days=3)), 15, 1.0)])
    svc = SpotService(Settings(spot_vat_pct=25.5), db, client, now=lambda: now)

    async def run():
        assert await svc.fetch_now()
        assert client.calls == [(local_midnight(date(2026, 12, 6)), local_midnight(date(2026, 12, 9)))]
        assert not svc.tomorrow_complete
        data = await svc.prices(2)
        assert data["enabled"] and data["source"] == "fake" and data["vat_pct"] == 25.5
        assert [d["date"] for d in data["days"]] == ["2026-12-07"]
        day = data["days"][0]
        assert day["complete"] and len(day["prices"]) == 96
        assert day["prices"][0]["ts"] == "2026-12-06T22:00:00+00:00"
        assert day["min"]["price"] == 0.0 and day["max"]["price"] == round(9.5 * 1.255, 3)
        # 12:15–12:30 Helsinki is period 49 (index 49) -> 4.9 c/kWh before VAT
        assert data["current"]["ts"] == "2026-12-07T10:15:00+00:00"
        assert data["current"]["price"] == round(4.9 * 1.255, 3)

        # tomorrow arrives; updated prices overwrite old ones
        client.result = _day(today, lambda i: 50.0) + _day(today + timedelta(days=1), minutes=60)
        assert await svc.fetch_now()
        assert svc.tomorrow_complete
        data = await svc.prices(2)
        assert [d["date"] for d in data["days"]] == ["2026-12-07", "2026-12-08"]
        assert data["days"][0]["avg"] == round(5.0 * 1.255, 3)
        assert len(data["days"][1]["prices"]) == 24 and data["days"][1]["complete"]

    asyncio.run(run())


def test_dst_day_has_92_quarter_hours(tmp_path):
    db = _db(tmp_path)
    d = date(2026, 3, 29)        # clocks go forward: 23 hours
    db.save_spot_prices(_day(d), "fake")
    svc = SpotService(Settings(), db, FakeClient([]), now=lambda: datetime(2026, 3, 29, 9, 0, tzinfo=UTC))
    data = asyncio.run(svc.prices(1))
    assert len(data["days"][0]["prices"]) == 92 and data["days"][0]["complete"]


def test_fetch_error_keeps_data_and_is_reported(tmp_path):
    db = _db(tmp_path)
    now = datetime(2026, 12, 7, 10, 0, tzinfo=UTC)
    db.save_spot_prices(_day(date(2026, 12, 7)), "fake")
    svc = SpotService(Settings(), db, FakeClient(SpotError("ENTSO-E HTTP 503: down")), now=lambda: now)

    async def run():
        assert not await svc.fetch_now()
        data = await svc.prices(2)
        assert data["last_error"] == "ENTSO-E HTTP 503: down" and len(data["days"]) == 1

    asyncio.run(run())
    assert svc.next_delay(False) == 1800


def test_next_delay_waits_for_tomorrows_prices():
    def svc_at(h, m, complete):
        t = datetime(2026, 12, 7, h, m, tzinfo=UTC) - timedelta(hours=2)    # Helsinki = UTC+2 in winter
        s = SpotService(Settings(), None, FakeClient([]), now=lambda: t)
        s.tomorrow_complete = complete
        return s

    assert svc_at(13, 30, False).next_delay(True) == 900            # waiting for publication
    assert svc_at(12, 15, False).next_delay(True) == 3600           # until 13:15
    assert svc_at(14, 0, True).next_delay(True) == 6 * 3600         # done today; capped at 6 h
    assert svc_at(9, 15, True).next_delay(True) == 4 * 3600


def test_disabled(tmp_path):
    svc = SpotService(Settings(spot_source="off"), _db(tmp_path))
    assert not svc.enabled
    assert not asyncio.run(svc.fetch_now())
    assert asyncio.run(svc.prices(2))["days"] == []
