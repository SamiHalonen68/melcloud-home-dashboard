"""Service flow with the simulated device and an in-memory database (no MySQL)."""
import asyncio
import os

os.environ.setdefault("SECRET_KEY", "test")
os.environ.setdefault("APP_PASSWORD_HASH", "test")

import pytest  # noqa: E402

from app.config import Settings  # noqa: E402
from app.core.alerts import Rule  # noqa: E402
from app.melcloud import FakeMelCloud  # noqa: E402
from app.service import CommandError, HeatService  # noqa: E402


class _RuleRow:
    def __init__(self, rule):
        self.rule = rule
        self.id = rule.id
        self.type = rule.type

    def to_rule(self):
        return self.rule


class MemDB:
    def __init__(self, rules):
        self._rules = [_RuleRow(r) for r in rules]
        self.readings, self.events, self.commands = [], [], []

    def init(self): pass
    def rules(self): return self._rules
    def active_alert_keys(self): return []
    def recent_commands(self, minutes): return []
    def save_reading(self, snap): self.readings.append(snap)
    def record_event(self, ev, rule_type): self.events.append((ev, rule_type))
    def purge_old_readings(self, days): return 0
    def log_command(self, *a): self.commands.append(a)


class MemNotifier:
    def __init__(self): self.sent = []
    async def send(self, ev): self.sent.append(ev)


def make(rules):
    s = Settings()
    db, n = MemDB(rules), MemNotifier()
    return HeatService(s, db, FakeMelCloud(s), n), db, n


def test_poll_saves_and_external_change_alerts():
    rule = Rule(1, "muutos", "change", "zone1.target_temp", external_only=True)
    svc, db, n = make([rule])

    async def run():
        await svc.reload_rules()
        assert await svc.poll_once()
        assert len(db.readings) == 1
        # own change through the API -> no alert
        await svc.set_zone_target("fake-1", 1, 22.0, "web")
        await svc.poll_once()
        assert n.sent == []
        # someone changes it at the thermostat -> alert
        svc.client.state["SetTemperatureZone1"] = 24.0
        await svc.poll_once()
        assert len(n.sent) == 1 and "22.0 → 24.0" in n.sent[0].message
        assert db.commands[0][1:4] == ("zone1.target_temp", 22.0, "web")

    asyncio.run(run())


def test_command_validation():
    svc, db, n = make([])

    async def run():
        await svc.poll_once()
        with pytest.raises(CommandError):
            await svc.set_zone_target("fake-1", 1, 35.0, "web")
        with pytest.raises(CommandError):
            await svc.set_zone_target("fake-1", 2, 21.0, "web")      # no zone 2
        with pytest.raises(CommandError):
            await svc.set_tank_target("nope", 50, "web")
        await svc.set_tank_target("fake-1", 52.4, "android")
        assert svc.client.state["SetTankWaterTemperature"] == 52

    asyncio.run(run())


def test_power_off_blocked_by_default_power_on_allowed():
    svc, db, n = make([])

    async def run():
        await svc.poll_once()
        svc.client.state["Power"] = False
        with pytest.raises(CommandError, match="ALLOW_POWER_OFF"):
            await svc.set_power("fake-1", False, "android")
        await svc.set_power("fake-1", True, "android")
        assert svc.client.state["Power"] is True
        assert svc.status()["limits"]["allow_power_off"] is False

    asyncio.run(run())


def test_refresh_now_bypasses_cache_and_polls():
    svc, db, n = make([])

    async def run():
        assert await svc.refresh_now()
        assert svc.client.cache_invalidations == 1
        assert len(db.readings) == 1
        # concurrent fetches are serialized by a lock; both store a reading
        await asyncio.gather(svc.refresh_now(), svc.poll_once())
        assert len(db.readings) == 3

    asyncio.run(run())


def test_fetch_failure_is_reported_and_offline_alert():
    rule = Rule(9, "offline", "offline", threshold=0)
    svc, db, n = make([rule])

    async def boom():
        raise RuntimeError("verkko poikki")

    async def run():
        await svc.reload_rules()
        await svc.poll_once()
        svc.client.fetch = boom
        await asyncio.sleep(0.01)
        assert not await svc.poll_once()
        assert "verkko poikki" in svc.last_error
        assert any(e.kind == "triggered" for e in n.sent)
        st = svc.status()
        assert st["devices"][0]["device_id"] == "fake-1"

    asyncio.run(run())
