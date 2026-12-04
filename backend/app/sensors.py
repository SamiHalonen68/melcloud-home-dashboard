"""Mobile Alerts / TFA WeatherHub sensors.

WeatherHub sensors upload their measurements to the Mobile Alerts cloud, from which they can
be read through a public REST API with just the device ID (no API key):

    POST https://www.data199.com/api/pv1/device/lastmeasurement   deviceids=ID1,ID2

The device ID effectively works as a read key, so the IDs are kept in the env file, not in the
code. The sensors send roughly every 7 minutes; there is no point in querying the API more
often than once a minute.

Settings (MOBILE_ALERTS_SENSORS), sensors separated by semicolons:
    ID=Name|channel:name|channel:name;ID2=Name2
e.g.
    0123456789AB=Olohuone|t2:Ulkona;0123456789CD=Lattia|t2:Lattia;0123456789EF=Yläaula

Channels: t1–t4 temperatures (°C), h humidity (%).
"""
from __future__ import annotations

import asyncio
import json
import logging
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional

log = logging.getLogger("lampo.sensors")

DEFAULT_URL = "https://www.data199.com/api/pv1/device/lastmeasurement"
CHANNELS = ("t1", "t2", "t3", "t4", "h")
DEFAULT_LABELS = {"t1": "Lämpötila", "t2": "Lisäanturi", "t3": "Anturi 3", "t4": "Anturi 4", "h": "Kosteus"}


def metric_key(sensor_id: str, channel: str) -> str:
    return f"sensor.{sensor_id}.{channel}"


def channel_unit(channel: str) -> str:
    return "%" if channel.startswith("h") else "°C"


@dataclass
class SensorConfig:
    id: str
    name: str
    labels: dict[str, str] = field(default_factory=dict)

    def label(self, channel: str) -> str:
        return self.labels.get(channel, DEFAULT_LABELS.get(channel, channel))

    def metric_labels(self) -> dict[str, str]:
        return {metric_key(self.id, ch): f"{self.name}: {self.label(ch)}" for ch in CHANNELS}


def parse_sensor_config(text: str) -> list[SensorConfig]:
    out: list[SensorConfig] = []
    for part in (text or "").split(";"):
        part = part.strip()
        if not part:
            continue
        head, *extra = part.split("|")
        sid, _, name = head.partition("=")
        sid = sid.strip().upper()
        if not sid.isalnum():
            raise ValueError(f"Invalid sensor ID: {sid!r}")
        labels = {}
        for e in extra:
            ch, _, lab = e.partition(":")
            if ch.strip() in CHANNELS and lab.strip():
                labels[ch.strip()] = lab.strip()
        out.append(SensorConfig(sid, name.strip() or sid, labels))
    return out


def parse_channel_ref(text: str) -> Optional[tuple[str, str]]:
    """'0123456789AB:t2' -> ('0123456789AB', 't2')"""
    if not text:
        return None
    sid, _, ch = text.partition(":")
    ch = ch.strip() or "t1"
    if ch not in CHANNELS:
        raise ValueError(f"Unknown sensor channel: {ch!r}")
    return sid.strip().upper(), ch


@dataclass
class SensorReading:
    sensor_id: str
    name: str
    ts: datetime                 # measurement time
    last_seen: datetime          # when the cloud last heard from the sensor
    low_battery: bool
    values: dict[str, float]

    def is_stale(self, now: datetime, max_age: timedelta) -> bool:
        return now - self.last_seen > max_age

    def metrics(self) -> dict[str, Any]:
        return {metric_key(self.sensor_id, ch): v for ch, v in self.values.items()}

    def to_dict(self, cfg: SensorConfig, now: datetime, max_age: timedelta) -> dict[str, Any]:
        return {
            "id": self.sensor_id,
            "name": cfg.name,
            "ts": self.ts.isoformat(),
            "last_seen": self.last_seen.isoformat(),
            "low_battery": self.low_battery,
            "stale": self.is_stale(now, max_age),
            "channels": [
                {"key": ch, "label": cfg.label(ch), "value": self.values[ch], "unit": channel_unit(ch),
                 "metric": metric_key(self.sensor_id, ch)}
                for ch in CHANNELS if ch in self.values
            ],
        }


def parse_response(data: dict[str, Any], configs: list[SensorConfig]) -> list[SensorReading]:
    if not data.get("success", False):
        raise RuntimeError(f"Mobile Alerts returned an error: {str(data)[:200]}")
    names = {c.id: c.name for c in configs}
    out = []
    for d in data.get("devices", []):
        sid = str(d.get("deviceid", "")).upper()
        m = d.get("measurement") or {}
        if not sid or "ts" not in m:
            continue
        values = {ch: float(m[ch]) for ch in CHANNELS if isinstance(m.get(ch), (int, float))}
        out.append(SensorReading(
            sensor_id=sid,
            name=names.get(sid, sid),
            ts=datetime.fromtimestamp(int(m["ts"]), timezone.utc),
            last_seen=datetime.fromtimestamp(int(d.get("lastseen", m["ts"])), timezone.utc),
            low_battery=bool(d.get("lowbattery") or m.get("lb")),
            values=values,
        ))
    return out


def _urllib_post(url: str, form: dict[str, str]) -> dict[str, Any]:
    req = urllib.request.Request(url, data=urllib.parse.urlencode(form).encode(),
                                 headers={"Content-Type": "application/x-www-form-urlencoded",
                                          "User-Agent": "lampo/1.0"}, method="POST")
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read())


class MobileAlertsClient:
    def __init__(self, configs: list[SensorConfig], url: str = DEFAULT_URL,
                 post: Callable[[str, dict[str, str]], dict[str, Any]] = _urllib_post):
        self.configs = configs
        self.url = url
        self._post = post

    async def fetch(self) -> list[SensorReading]:
        data = await asyncio.to_thread(self._post, self.url, {"deviceids": ",".join(c.id for c in self.configs)})
        return parse_response(data, self.configs)
