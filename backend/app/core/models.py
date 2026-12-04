"""Device-independent data models.

All other code deals only with these classes. Raw MELCloud data is converted into them in
normalize.py, so if Mitsubishi changes its API, only that file needs fixing.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Any, Optional


@dataclass
class ZoneState:
    index: int                      # 1 or 2
    room_temp: Optional[float] = None
    target_temp: Optional[float] = None
    mode: Optional[str] = None      # e.g. HeatRoomTemperature / HeatFlowTemperature / HeatCurve


@dataclass
class DeviceSnapshot:
    device_id: str
    name: str
    ts: datetime
    power: Optional[bool] = None
    standby: Optional[bool] = None
    operation_status: Optional[str] = None   # e.g. Stop / HotWater / Heating
    zones: list[ZoneState] = field(default_factory=list)
    tank_temp: Optional[float] = None
    tank_target: Optional[float] = None
    forced_hot_water: Optional[bool] = None
    outdoor_temp: Optional[float] = None
    error_code: Optional[str] = None
    raw: dict[str, Any] = field(default_factory=dict)

    def zone(self, index: int) -> Optional[ZoneState]:
        return next((z for z in self.zones if z.index == index), None)

    def metrics(self) -> dict[str, Any]:
        """Flat key-value view for the alert engine."""
        m: dict[str, Any] = {
            "power": self.power,
            "standby": self.standby,
            "operation_status": self.operation_status,
            "tank.temp": self.tank_temp,
            "tank.target": self.tank_target,
            "forced_hot_water": self.forced_hot_water,
            "outdoor.temp": self.outdoor_temp,
            "error_code": self.error_code,
        }
        for z in self.zones:
            m[f"zone{z.index}.room_temp"] = z.room_temp
            m[f"zone{z.index}.target_temp"] = z.target_temp
            m[f"zone{z.index}.mode"] = z.mode
        return m

    def to_dict(self, include_raw: bool = False) -> dict[str, Any]:
        d = asdict(self)
        d["ts"] = self.ts.isoformat()
        if not include_raw:
            d.pop("raw", None)
        return d


# Human-readable metric names (alert messages and UI, hence Finnish)
METRIC_LABELS: dict[str, str] = {
    "zone1.room_temp": "Vyöhyke 1 huonelämpö",
    "zone1.target_temp": "Vyöhyke 1 tavoitelämpö",
    "zone1.mode": "Vyöhyke 1 ohjaustapa",
    "zone2.room_temp": "Vyöhyke 2 huonelämpö",
    "zone2.target_temp": "Vyöhyke 2 tavoitelämpö",
    "zone2.mode": "Vyöhyke 2 ohjaustapa",
    "tank.temp": "Käyttöveden lämpötila",
    "tank.target": "Käyttöveden tavoitelämpö",
    "outdoor.temp": "Ulkolämpötila",
    "power": "Virta",
    "standby": "Valmiustila",
    "operation_status": "Toimintatila",
    "forced_hot_water": "Pakotettu käyttövesi",
    "error_code": "Virhekoodi",
}

TEMPERATURE_METRICS = {k for k in METRIC_LABELS if k.endswith("_temp") or k.startswith("tank.") or k == "outdoor.temp"}

# Metrics of external sensors (WeatherHub), e.g. "sensor.0123456789AB.t2": "Olohuone: Ulkona".
# Filled from the settings at startup (register_sensor_labels).
SENSOR_METRIC_LABELS: dict[str, str] = {}


def register_sensor_labels(labels: dict[str, str]) -> None:
    SENSOR_METRIC_LABELS.clear()
    SENSOR_METRIC_LABELS.update(labels)


def all_metric_labels() -> dict[str, str]:
    return {**METRIC_LABELS, **SENSOR_METRIC_LABELS}


def is_known_metric(metric: str | None) -> bool:
    return bool(metric) and (metric in METRIC_LABELS or metric in SENSOR_METRIC_LABELS)


def metric_label(metric: str) -> str:
    return METRIC_LABELS.get(metric) or SENSOR_METRIC_LABELS.get(metric, metric)
