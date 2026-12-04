"""Conversion of raw MELCloud Home data into a DeviceSnapshot.

The MELCloud Home API is not officially documented. Device settings usually arrive as a list
like [{"name": "SetTemperatureZone1", "value": "21.5"}, ...] or as a dictionary, and the
values are often strings ("True", "21.5").

KEYMAP lists the possible keys for each field; lookups are case-insensitive. If a field stays
empty, run `python -m app.tools.dump_raw`, find the right key name and add it here.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable, Optional

from .models import DeviceSnapshot, ZoneState

KEYMAP: dict[str, list[str]] = {
    "power": ["Power"],
    "standby": ["InStandbyMode", "Standby"],
    "operation_status": ["OperationMode", "OperationStatus"],
    "tank_temp": ["TankWaterTemperature"],
    "tank_target": ["SetTankWaterTemperature"],
    "forced_hot_water": ["ForcedHotWaterMode"],
    "outdoor_temp": ["OutdoorTemperature", "OutdoorTemp"],
    "error_code": ["ErrorCode"],
    "in_error": ["IsInError", "InError"],
    "has_zone2": ["HasZone2"],
    "zone_room": ["RoomTemperatureZone{n}"],
    "zone_target": ["SetTemperatureZone{n}"],
    "zone_mode": ["OperationModeZone{n}"],
}


def flatten_settings(raw: Any) -> dict[str, Any]:
    """Returns the settings as a dictionary with lower-case keys."""
    out: dict[str, Any] = {}

    def add_items(items: Iterable[Any]) -> None:
        for item in items:
            if isinstance(item, dict) and "name" in item and "value" in item:
                out[str(item["name"]).lower()] = item["value"]

    if isinstance(raw, list):
        add_items(raw)
    elif isinstance(raw, dict):
        for k, v in raw.items():
            if k.lower() == "settings" and isinstance(v, list):
                add_items(v)
            elif not isinstance(v, (dict, list)):
                out.setdefault(k.lower(), v)
    return out


def _lookup(settings: dict[str, Any], candidates: list[str], n: int | None = None) -> Any:
    for c in candidates:
        key = (c.format(n=n) if n is not None else c).lower()
        if key in settings and settings[key] not in (None, ""):
            return settings[key]
    return None


def to_float(v: Any) -> Optional[float]:
    if v is None or isinstance(v, bool):
        return None
    try:
        return round(float(str(v).replace(",", ".")), 1)
    except ValueError:
        return None


def to_bool(v: Any) -> Optional[bool]:
    if v is None:
        return None
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s in ("true", "1", "on", "yes"):
        return True
    if s in ("false", "0", "off", "no"):
        return False
    return None


def normalize(device_id: str, name: str, raw: Any, ts: datetime | None = None) -> DeviceSnapshot:
    s = flatten_settings(raw)
    ts = ts or datetime.now(timezone.utc)

    zones: list[ZoneState] = []
    has_zone2 = to_bool(_lookup(s, KEYMAP["has_zone2"]))
    for n in (1, 2):
        room = to_float(_lookup(s, KEYMAP["zone_room"], n))
        target = to_float(_lookup(s, KEYMAP["zone_target"], n))
        mode = _lookup(s, KEYMAP["zone_mode"], n)
        if n == 2 and has_zone2 is False:
            continue
        if n == 1 or room is not None or target is not None:
            zones.append(ZoneState(index=n, room_temp=room, target_temp=target,
                                   mode=str(mode) if mode is not None else None))

    error = _lookup(s, KEYMAP["error_code"])
    in_error = to_bool(_lookup(s, KEYMAP["in_error"]))
    error_code: Optional[str] = None
    if error not in (None, "", "0", 0, "8000"):   # 8000 = "no error" in Mitsubishi's codes
        error_code = str(error)
    elif in_error:
        error_code = "unknown"

    op = _lookup(s, KEYMAP["operation_status"])
    return DeviceSnapshot(
        device_id=str(device_id),
        name=name,
        ts=ts,
        power=to_bool(_lookup(s, KEYMAP["power"])),
        standby=to_bool(_lookup(s, KEYMAP["standby"])),
        operation_status=str(op) if op is not None else None,
        zones=zones,
        tank_temp=to_float(_lookup(s, KEYMAP["tank_temp"])),
        tank_target=to_float(_lookup(s, KEYMAP["tank_target"])),
        forced_hot_water=to_bool(_lookup(s, KEYMAP["forced_hot_water"])),
        outdoor_temp=to_float(_lookup(s, KEYMAP["outdoor_temp"])),
        error_code=error_code,
        raw=raw if isinstance(raw, dict) else {"settings": raw},
    )
