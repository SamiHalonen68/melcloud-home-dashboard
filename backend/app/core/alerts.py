"""Alert engine.

Pure Python without database or network dependencies, so it can be tested on its own
(tests/test_core.py). Alert messages are in Finnish because they are shown to the user.

Rule types:
  below    value < threshold for at least min_duration_s seconds -> alert.
           Clears when value >= threshold + hysteresis.
  above    value > threshold for at least min_duration_s seconds -> alert.
           Clears when value <= threshold - hysteresis.
  change   the value changed since the previous reading. external_only=True ignores
           changes made by this server itself (e.g. web/Android).
  error    the device reports an error code. Clears when the error clears.
  offline  no new data for `threshold` minutes.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Iterable, Optional

from .models import metric_label

RULE_TYPES = ("below", "above", "change", "error", "offline")
SEVERITIES = ("info", "warning", "critical")


@dataclass
class Rule:
    id: int
    name: str
    type: str
    metric: Optional[str] = None
    threshold: Optional[float] = None
    hysteresis: float = 0.5
    min_duration_s: int = 0
    external_only: bool = True
    cooldown_s: int = 0
    severity: str = "warning"
    enabled: bool = True
    device_id: Optional[str] = None      # None = applies to all devices

    def applies_to(self, device_id: str) -> bool:
        return self.enabled and (self.device_id is None or self.device_id == device_id)


@dataclass
class OwnCommand:
    """A change made by this server. Used to tell external changes apart."""
    device_id: str
    metric: str
    value: Any
    ts: datetime


@dataclass
class AlertEvent:
    rule_id: int
    rule_name: str
    device_id: str
    kind: str              # "triggered" | "resolved"
    severity: str
    message: str
    value: Any
    ts: datetime


@dataclass
class _RuleState:
    active: bool = False
    pending_since: Optional[datetime] = None
    last_fired: Optional[datetime] = None


def _fmt(v: Any) -> str:
    if isinstance(v, bool):
        return "päällä" if v else "pois"
    if isinstance(v, float):
        return f"{v:.1f}"
    return "–" if v is None else str(v)


def _unit(metric: Optional[str]) -> str:
    if metric and metric.startswith("sensor."):        # sensor.<id>.t1 / .h
        return " %" if metric.rsplit(".", 1)[-1].startswith("h") else " °C"
    if metric and (metric.endswith("_temp") or metric.startswith("tank.") or metric == "outdoor.temp"):
        return " °C"
    return ""


def _values_equal(a: Any, b: Any) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
        return abs(float(a) - float(b)) < 0.1
    return a == b


@dataclass
class AlertEngine:
    own_command_window: timedelta = timedelta(minutes=10)
    _state: dict[tuple[int, str], _RuleState] = field(default_factory=dict)

    # -- state -------------------------------------------------------------
    def restore_active(self, active: Iterable[tuple[int, str]]) -> None:
        """Called at startup: alerts still open in the database don't fire again."""
        for rule_id, device_id in active:
            self._st(rule_id, device_id).active = True

    def forget_rule(self, rule_id: int) -> None:
        for key in [k for k in self._state if k[0] == rule_id]:
            del self._state[key]

    def _st(self, rule_id: int, device_id: str) -> _RuleState:
        return self._state.setdefault((rule_id, device_id), _RuleState())

    # -- evaluation --------------------------------------------------------
    def evaluate(
        self,
        rules: Iterable[Rule],
        device_id: str,
        device_name: str,
        prev: Optional[dict[str, Any]],
        curr: dict[str, Any],
        now: datetime,
        own_commands: Iterable[OwnCommand] = (),
    ) -> list[AlertEvent]:
        events: list[AlertEvent] = []
        cmds = list(own_commands)
        for rule in rules:
            if not rule.applies_to(device_id) or rule.type == "offline":
                continue
            st = self._st(rule.id, device_id)
            if rule.type in ("below", "above"):
                ev = self._threshold(rule, st, device_id, device_name, curr.get(rule.metric or ""), now)
            elif rule.type == "change":
                ev = self._change(rule, st, device_id, device_name, prev, curr, now, cmds)
            elif rule.type == "error":
                ev = self._error(rule, st, device_id, device_name, curr.get("error_code"), now)
            else:
                ev = None
            if ev:
                events.append(ev)
        return events

    def evaluate_offline(
        self, rules: Iterable[Rule], device_id: str, device_name: str,
        last_ok: Optional[datetime], now: datetime,
    ) -> list[AlertEvent]:
        events: list[AlertEvent] = []
        for rule in rules:
            if not rule.applies_to(device_id) or rule.type != "offline":
                continue
            st = self._st(rule.id, device_id)
            limit = timedelta(minutes=rule.threshold if rule.threshold is not None else 15)
            stale = last_ok is None or now - last_ok > limit
            if stale and not st.active:
                st.active = True
                st.last_fired = now
                since = f" (viimeisin data {last_ok:%d.%m. %H:%M})" if last_ok else ""
                events.append(self._event(rule, device_id, "triggered", now, None,
                              f"{device_name}: ei yhteyttä MELCloudiin yli {int(limit.total_seconds() // 60)} min{since}"))
            elif not stale and st.active:
                st.active = False
                events.append(self._event(rule, device_id, "resolved", now, None,
                              f"{device_name}: yhteys MELCloudiin palautui"))
        return events

    # -- rule types --------------------------------------------------------
    def _threshold(self, rule: Rule, st: _RuleState, device_id: str, name: str,
                   value: Any, now: datetime) -> Optional[AlertEvent]:
        if value is None or rule.threshold is None or isinstance(value, bool):
            return None
        value = float(value)
        lim = rule.threshold
        label = metric_label(rule.metric or "")
        unit = _unit(rule.metric)
        if rule.type == "below":
            breach = value < lim
            cleared = value >= lim + rule.hysteresis
            word = "alle"
        else:
            breach = value > lim
            cleared = value <= lim - rule.hysteresis
            word = "yli"

        if not st.active:
            if breach:
                if st.pending_since is None:
                    st.pending_since = now
                if (now - st.pending_since).total_seconds() >= rule.min_duration_s:
                    st.active = True
                    st.pending_since = None
                    st.last_fired = now
                    return self._event(rule, device_id, "triggered", now, value,
                                       f"{name}: {label} {_fmt(value)}{unit} – {word} rajan {_fmt(lim)}{unit}")
            else:
                st.pending_since = None
        elif cleared:
            st.active = False
            return self._event(rule, device_id, "resolved", now, value,
                               f"{name}: {label} palautui ({_fmt(value)}{unit})")
        return None

    def _change(self, rule: Rule, st: _RuleState, device_id: str, name: str,
                prev: Optional[dict[str, Any]], curr: dict[str, Any], now: datetime,
                cmds: list[OwnCommand]) -> Optional[AlertEvent]:
        if prev is None or not rule.metric:
            return None
        old, new = prev.get(rule.metric), curr.get(rule.metric)
        if old is None or new is None or _values_equal(old, new):
            return None
        if rule.external_only and self._is_own_change(device_id, rule.metric, new, now, cmds):
            return None
        if st.last_fired and rule.cooldown_s and (now - st.last_fired).total_seconds() < rule.cooldown_s:
            return None
        st.last_fired = now
        unit = _unit(rule.metric)
        origin = " (muutos tehty muualta, esim. huonesäätimestä tai MELCloud-sovelluksesta)" if rule.external_only else ""
        return self._event(rule, device_id, "triggered", now, new,
                           f"{name}: {metric_label(rule.metric)} muuttui {_fmt(old)} → {_fmt(new)}{unit}{origin}")

    def _error(self, rule: Rule, st: _RuleState, device_id: str, name: str,
               code: Any, now: datetime) -> Optional[AlertEvent]:
        if code and not st.active:
            st.active = True
            st.last_fired = now
            return self._event(rule, device_id, "triggered", now, code, f"{name}: laite ilmoittaa virheestä (koodi {code})")
        if not code and st.active:
            st.active = False
            return self._event(rule, device_id, "resolved", now, None, f"{name}: virhetila poistui")
        return None

    def _is_own_change(self, device_id: str, metric: str, new: Any, now: datetime,
                       cmds: list[OwnCommand]) -> bool:
        for c in cmds:
            if c.device_id == device_id and c.metric == metric and now - c.ts <= self.own_command_window:
                if _values_equal(c.value, new):
                    return True
        return False

    @staticmethod
    def _event(rule: Rule, device_id: str, kind: str, now: datetime, value: Any, msg: str) -> AlertEvent:
        return AlertEvent(rule.id, rule.name, device_id, kind, rule.severity, msg, value, now)


# Default rules created in an empty database on first start (names are shown in the UI)
DEFAULT_RULES: list[dict[str, Any]] = [
    {"name": "Tavoitelämpöä muutettu muualta (vyöhyke 1)", "type": "change",
     "metric": "zone1.target_temp", "external_only": True, "severity": "info"},
    {"name": "Huone liian kylmä (vyöhyke 1)", "type": "below", "metric": "zone1.room_temp",
     "threshold": 19.0, "hysteresis": 0.5, "min_duration_s": 900, "severity": "warning"},
    {"name": "Huone liian lämmin (vyöhyke 1)", "type": "above", "metric": "zone1.room_temp",
     "threshold": 24.0, "hysteresis": 0.5, "min_duration_s": 900, "severity": "warning"},
    {"name": "Käyttövesi loppumassa", "type": "below", "metric": "tank.temp",
     "threshold": 40.0, "hysteresis": 3.0, "min_duration_s": 120, "severity": "warning"},
    {"name": "Laitevirhe", "type": "error", "severity": "critical"},
    {"name": "Ei yhteyttä MELCloudiin", "type": "offline", "threshold": 15, "severity": "critical"},
]
