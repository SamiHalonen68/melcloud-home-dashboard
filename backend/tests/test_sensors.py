"""Mobile Alerts / WeatherHub sensors: settings, API response and service flow."""
import asyncio
import os
from datetime import datetime, timedelta, timezone

os.environ.setdefault("SECRET_KEY", "test")
os.environ.setdefault("APP_PASSWORD_HASH", "test")

import pytest  # noqa: E402

from app.config import Settings  # noqa: E402
from app.core.alerts import Rule  # noqa: E402
from app.core.models import is_known_metric, metric_label  # noqa: E402
from app.melcloud import FakeMelCloud  # noqa: E402
from app.sensors import (MobileAlertsClient, parse_channel_ref, parse_response,  # noqa: E402
                         parse_sensor_config)
from app.service import HeatService  # noqa: E402

OUT = "AAAA0000BBBB"     # made-up IDs
FLOOR = "CCCC1111DDDD"
# Relative to the real clock, because poll_once() uses the current time to judge staleness
T0 = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(minutes=10)


def api_response(ts, outdoor=-5.2, floor=26.4, lastseen=None):
    ts_i = int(ts.timestamp())
    return {"success": True, "devices": [
        {"deviceid": OUT, "lastseen": int((lastseen or ts).timestamp()), "lowbattery": False,
         "measurement": {"idx": 1, "ts": ts_i, "c": ts_i, "lb": False, "t1": 21.8, "t2": outdoor, "h": 27.0}},
        {"deviceid": FLOOR, "lastseen": ts_i, "lowbattery": True,
         "measurement": {"idx": 2, "ts": ts_i, "c": ts_i, "lb": True, "t1": 24.6, "t2": floor}},
    ]}


def test_parse_config_and_labels():
    cfgs = parse_sensor_config(f" {OUT.lower()}=Olohuone|t2:Ulkona ; {FLOOR}=Lattia|t2:Lattia|x:ohita ;")
    assert [c.id for c in cfgs] == [OUT, FLOOR]
    assert cfgs[0].label("t2") == "Ulkona" and cfgs[0].label("h") == "Kosteus"
    assert cfgs[0].metric_labels()[f"sensor.{OUT}.t2"] == "Olohuone: Ulkona"
    assert parse_channel_ref(f"{OUT}:t2") == (OUT, "t2")
    assert parse_channel_ref("") is None
    with pytest.raises(ValueError):
        parse_sensor_config("ei-kelpaa=x")
    with pytest.raises(ValueError):
        parse_channel_ref(f"{OUT}:t9")


def test_parse_response():
    cfgs = parse_sensor_config(f"{OUT}=Olohuone;{FLOOR}=Lattia")
    rs = parse_response(api_response(T0), cfgs)
    assert rs[0].values == {"t1": 21.8, "t2": -5.2, "h": 27.0} and rs[0].name == "Olohuone"
    assert rs[1].low_battery is True and rs[1].ts == T0
    with pytest.raises(RuntimeError):
        parse_response({"success": False}, cfgs)


class MemDB:
    def __init__(self, rules):
        self._rules = [type("R", (), {"id": r.id, "type": r.type, "to_rule": lambda self, r=r: r})() for r in rules]
        self.readings, self.sensor_rows, self.events = [], [], []

    def init(self): pass
    def rules(self): return self._rules
    def active_alert_keys(self): return []
    def recent_commands(self, minutes): return []
    def save_reading(self, snap): self.readings.append(snap)
    def record_event(self, ev, rule_type): self.events.append(ev)
    def purge_old_readings(self, days): return 0
    def log_command(self, *a): pass

    def save_sensor_reading(self, r):
        if any(x.sensor_id == r.sensor_id and x.ts == r.ts for x in self.sensor_rows):
            return False
        self.sensor_rows.append(r)
        return True


class MemNotifier:
    def __init__(self): self.sent = []
    async def send(self, ev): self.sent.append(ev)


def make(rules, responses):
    s = Settings(secret_key="x", app_password_hash="x", mobile_alerts_sensors=f"{OUT}=Olohuone|t2:Ulkona;{FLOOR}=Lattia|t2:Lattia",
                 outdoor_sensor=f"{OUT}:t2", sensor_stale_after_min=30)
    queue = list(responses)
    client = MobileAlertsClient(parse_sensor_config(s.mobile_alerts_sensors), post=lambda url, form: queue.pop(0))
    db, n = MemDB(rules), MemNotifier()
    return HeatService(s, db, FakeMelCloud(s), n, sensor_client=client), db, n


def test_outdoor_temp_from_sensor_and_dedup():
    svc, db, n = make([], [api_response(T0), api_response(T0)])

    async def run():
        await svc.reload_rules()
        assert await svc.poll_sensors(now=T0 + timedelta(minutes=2))
        assert await svc.poll_sensors(now=T0 + timedelta(minutes=5))      # the same measurement again
        assert len(db.sensor_rows) == 2                                    # no duplicates
        await svc.poll_once()
        assert db.readings[-1].outdoor_temp is not None                    # FakeMelCloud's value replaced
        st = svc.status()
        names = {s["name"]: s for s in st["sensors"]}
        assert names["Lattia"]["low_battery"] is True
        assert [c["label"] for c in names["Olohuone"]["channels"]] == ["Lämpötila", "Ulkona", "Kosteus"]

    asyncio.run(run())
    assert svc.outdoor_temp_from_sensor(T0 + timedelta(minutes=5)) == -5.2
    # a stale reading is not used as the outdoor temperature
    assert svc.outdoor_temp_from_sensor(T0 + timedelta(hours=2)) is None


def test_sensor_threshold_alert_and_labels():
    rule = Rule(7, "Lattia liian lämmin", "above", f"sensor.{FLOOR}.t2", threshold=28.0,
                hysteresis=1.0, min_duration_s=0, severity="warning")
    svc, db, n = make([rule], [api_response(T0, floor=27.0), api_response(T0 + timedelta(minutes=7), floor=29.5),
                               api_response(T0 + timedelta(minutes=14), floor=26.5)])
    assert is_known_metric(f"sensor.{FLOOR}.t2") and metric_label(f"sensor.{FLOOR}.t2") == "Lattia: Lattia"

    async def run():
        await svc.reload_rules()
        await svc.poll_sensors(now=T0)
        assert n.sent == []
        await svc.poll_sensors(now=T0 + timedelta(minutes=7))
        assert len(n.sent) == 1 and n.sent[0].kind == "triggered"
        assert "29.5 °C" in n.sent[0].message and n.sent[0].device_id == f"wh:{FLOOR}"
        await svc.poll_sensors(now=T0 + timedelta(minutes=14))
        assert n.sent[-1].kind == "resolved"

    asyncio.run(run())


def test_fetch_failure_is_reported():
    def boom(url, form):
        raise OSError("verkko poikki")

    s = Settings(secret_key="x", app_password_hash="x", mobile_alerts_sensors=f"{OUT}=Olohuone")
    client = MobileAlertsClient(parse_sensor_config(s.mobile_alerts_sensors), post=boom)
    svc = HeatService(s, MemDB([]), FakeMelCloud(s), MemNotifier(), sensor_client=client)
    assert asyncio.run(svc.poll_sensors()) is False
    assert "verkko poikki" in svc.sensor_error
    assert svc.status()["sensors"][0]["stale"] is True
