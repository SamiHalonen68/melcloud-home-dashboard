from datetime import datetime, timedelta, timezone

from app.core.alerts import AlertEngine, OwnCommand, Rule
from app.core.normalize import normalize
from app.core.security import (LoginRateLimiter, create_token, hash_password,
                               verify_password, verify_token)

T0 = datetime(2026, 11, 25, 12, 0, tzinfo=timezone.utc)


def m(**kw):
    base = {"zone1.room_temp": 21.0, "zone1.target_temp": 21.0, "tank.temp": 48.0, "error_code": None}
    base.update(kw)
    return base


# --- normalize -------------------------------------------------------------

def test_normalize_settings_list():
    raw = {"id": "abc", "settings": [
        {"name": "Power", "value": "True"},
        {"name": "RoomTemperatureZone1", "value": "21.5"},
        {"name": "SetTemperatureZone1", "value": "22"},
        {"name": "HasZone2", "value": "False"},
        {"name": "TankWaterTemperature", "value": "47.5"},
        {"name": "SetTankWaterTemperature", "value": "50"},
        {"name": "ForcedHotWaterMode", "value": "False"},
        {"name": "ErrorCode", "value": "8000"},
    ]}
    s = normalize("abc", "VILP", raw, T0)
    assert s.power is True
    assert len(s.zones) == 1
    assert s.zone(1).room_temp == 21.5 and s.zone(1).target_temp == 22.0
    assert s.tank_temp == 47.5 and s.tank_target == 50.0
    assert s.forced_hot_water is False
    assert s.error_code is None
    assert s.metrics()["zone1.room_temp"] == 21.5


def test_normalize_flat_dict_case_insensitive_zone2():
    raw = {"power": True, "roomTemperatureZone1": 20.1, "setTemperatureZone1": 21,
           "roomTemperatureZone2": 19.0, "setTemperatureZone2": 20, "errorCode": "P6"}
    s = normalize("x", "X", raw, T0)
    assert [z.index for z in s.zones] == [1, 2]
    assert s.error_code == "P6"


# --- alerts ----------------------------------------------------------------

def test_below_with_duration_and_hysteresis():
    eng = AlertEngine()
    r = Rule(1, "kylmä", "below", "zone1.room_temp", threshold=19.0, hysteresis=0.5, min_duration_s=600)
    ev = eng.evaluate([r], "d", "VILP", None, m(**{"zone1.room_temp": 18.5}), T0)
    assert ev == []                                   # not yet, duration not reached
    ev = eng.evaluate([r], "d", "VILP", None, m(**{"zone1.room_temp": 18.4}), T0 + timedelta(minutes=10))
    assert len(ev) == 1 and ev[0].kind == "triggered"
    ev = eng.evaluate([r], "d", "VILP", None, m(**{"zone1.room_temp": 19.2}), T0 + timedelta(minutes=11))
    assert ev == []                                   # hysteresis: not recovered yet
    ev = eng.evaluate([r], "d", "VILP", None, m(**{"zone1.room_temp": 19.5}), T0 + timedelta(minutes=12))
    assert len(ev) == 1 and ev[0].kind == "resolved"


def test_below_pending_resets_if_value_recovers():
    eng = AlertEngine()
    r = Rule(1, "kylmä", "below", "zone1.room_temp", threshold=19.0, min_duration_s=600)
    eng.evaluate([r], "d", "V", None, m(**{"zone1.room_temp": 18.0}), T0)
    eng.evaluate([r], "d", "V", None, m(**{"zone1.room_temp": 19.1}), T0 + timedelta(minutes=5))
    ev = eng.evaluate([r], "d", "V", None, m(**{"zone1.room_temp": 18.0}), T0 + timedelta(minutes=11))
    assert ev == []


def test_tank_drop_above_rule():
    eng = AlertEngine()
    r = Rule(2, "vesi", "below", "tank.temp", threshold=40, hysteresis=3)
    ev = eng.evaluate([r], "d", "V", None, m(**{"tank.temp": 38.0}), T0)
    assert ev[0].kind == "triggered" and "Käyttöveden" in ev[0].message


def test_external_change_detected_and_own_change_ignored():
    eng = AlertEngine()
    r = Rule(3, "muutos", "change", "zone1.target_temp", external_only=True)
    prev, curr = m(), m(**{"zone1.target_temp": 23.0})
    ev = eng.evaluate([r], "d", "V", prev, curr, T0)
    assert len(ev) == 1 and "21.0 → 23.0" in ev[0].message

    own = [OwnCommand("d", "zone1.target_temp", 22.0, T0 - timedelta(minutes=2))]
    ev = eng.evaluate([r], "d", "V", m(), m(**{"zone1.target_temp": 22.0}), T0, own)
    assert ev == []


def test_change_cooldown():
    eng = AlertEngine()
    r = Rule(3, "muutos", "change", "zone1.target_temp", cooldown_s=600)
    assert eng.evaluate([r], "d", "V", m(), m(**{"zone1.target_temp": 22.0}), T0)
    assert not eng.evaluate([r], "d", "V", m(**{"zone1.target_temp": 22.0}),
                            m(**{"zone1.target_temp": 23.0}), T0 + timedelta(minutes=1))


def test_error_and_offline():
    eng = AlertEngine()
    err = Rule(4, "virhe", "error")
    assert eng.evaluate([err], "d", "V", None, m(error_code="P6"), T0)[0].kind == "triggered"
    assert eng.evaluate([err], "d", "V", None, m(error_code="P6"), T0) == []
    assert eng.evaluate([err], "d", "V", None, m(), T0)[0].kind == "resolved"

    off = Rule(5, "offline", "offline", threshold=15)
    assert eng.evaluate_offline([off], "d", "V", T0, T0 + timedelta(minutes=5)) == []
    ev = eng.evaluate_offline([off], "d", "V", T0, T0 + timedelta(minutes=20))
    assert ev[0].kind == "triggered"
    assert eng.evaluate_offline([off], "d", "V", T0 + timedelta(minutes=21), T0 + timedelta(minutes=21))[0].kind == "resolved"


def test_restore_active_prevents_duplicate():
    eng = AlertEngine()
    eng.restore_active([(1, "d")])
    r = Rule(1, "kylmä", "below", "zone1.room_temp", threshold=19.0)
    assert eng.evaluate([r], "d", "V", None, m(**{"zone1.room_temp": 18.0}), T0) == []


def test_disabled_and_device_scoped_rules():
    eng = AlertEngine()
    r1 = Rule(1, "x", "below", "tank.temp", threshold=40, enabled=False)
    r2 = Rule(2, "y", "below", "tank.temp", threshold=40, device_id="other")
    assert eng.evaluate([r1, r2], "d", "V", None, m(**{"tank.temp": 30.0}), T0) == []


# --- security --------------------------------------------------------------

def test_password_and_token():
    h = hash_password("salainen", iterations=1000)
    assert verify_password("salainen", h)
    assert not verify_password("väärä", h)
    tok = create_token("s3cret", 60, now=1000)
    assert verify_token(tok, "s3cret", now=1030)["sub"] == "owner"
    assert verify_token(tok, "s3cret", now=1061) is None
    assert verify_token(tok, "toinen", now=1030) is None
    assert verify_token(tok[:-2] + "xx", "s3cret", now=1030) is None


def test_rate_limiter():
    rl = LoginRateLimiter(max_attempts=2, window_s=60)
    rl.fail("ip", now=0); rl.fail("ip", now=1)
    assert not rl.allowed("ip", now=2)
    assert rl.allowed("ip", now=100)
