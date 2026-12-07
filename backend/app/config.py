"""Settings from environment variables (in production systemd reads them from /etc/lampo/lampo.env)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(name: str, default: str | None = None, required: bool = False) -> str:
    v = os.environ.get(name, default)
    if required and not v:
        raise RuntimeError(f"Environment variable {name} is missing")
    return v or ""


def _float(name: str, default: float) -> float:
    return float(os.environ.get(name, default))


def _int(name: str, default: int) -> int:
    return int(os.environ.get(name, default))


def _bool(name: str, default: bool) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    # MELCloud Home
    melcloud_backend: str = field(default_factory=lambda: _env("MELCLOUD_BACKEND", "pymelcloudhome"))  # or "fake"
    melcloud_email: str = field(default_factory=lambda: _env("MELCLOUD_EMAIL"))
    melcloud_password: str = field(default_factory=lambda: _env("MELCLOUD_PASSWORD"))
    melcloud_chromium_path: str = field(default_factory=lambda: _env("MELCLOUD_CHROMIUM_PATH"))
    poll_interval_s: int = field(default_factory=lambda: max(30, _int("POLL_INTERVAL_S", 60)))

    # Database
    database_url: str = field(default_factory=lambda: _env(
        "DATABASE_URL", "mysql+pymysql://lampo:lampo@127.0.0.1:3306/lampo?charset=utf8mb4"))
    readings_retention_days: int = field(default_factory=lambda: _int("READINGS_RETENTION_DAYS", 730))

    # Authentication
    secret_key: str = field(default_factory=lambda: _env("SECRET_KEY", required=True))
    app_password_hash: str = field(default_factory=lambda: _env("APP_PASSWORD_HASH", required=True))
    token_ttl_days: int = field(default_factory=lambda: _int("TOKEN_TTL_DAYS", 30))

    # Notifications (ntfy)
    ntfy_url: str = field(default_factory=lambda: _env("NTFY_URL", "https://ntfy.sh"))
    ntfy_topic: str = field(default_factory=lambda: _env("NTFY_TOPIC"))
    ntfy_token: str = field(default_factory=lambda: _env("NTFY_TOKEN"))
    notify_resolved: bool = field(default_factory=lambda: _bool("NOTIFY_RESOLVED", True))

    # Notifications to the Android app (FCM HTTP v1, service account key JSON)
    fcm_service_account_file: str = field(default_factory=lambda: _env("FCM_SERVICE_ACCOUNT_FILE"))

    # External sensors: Mobile Alerts / TFA WeatherHub (see app/sensors.py)
    mobile_alerts_sensors: str = field(default_factory=lambda: _env("MOBILE_ALERTS_SENSORS"))
    mobile_alerts_url: str = field(default_factory=lambda: _env(
        "MOBILE_ALERTS_URL", "https://www.data199.com/api/pv1/device/lastmeasurement"))
    mobile_alerts_interval_s: int = field(default_factory=lambda: max(60, _int("MOBILE_ALERTS_INTERVAL_S", 180)))
    # Outdoor temperature from a sensor instead of MELCloud, format SENSOR_ID:channel (e.g. 0123456789AB:t2)
    outdoor_sensor: str = field(default_factory=lambda: _env("OUTDOOR_SENSOR"))
    # A sensor reading is considered stale after this (not used as outdoor temperature or for alerts)
    sensor_stale_after_min: int = field(default_factory=lambda: _int("SENSOR_STALE_AFTER_MIN", 30))

    # Electricity consumption from Oma Helen (see app/energy.py). Disabled without credentials.
    helen_username: str = field(default_factory=lambda: _env("HELEN_USERNAME"))
    helen_password: str = field(default_factory=lambda: _env("HELEN_PASSWORD"))
    helen_interval_h: float = field(default_factory=lambda: max(1.0, _float("HELEN_INTERVAL_H", 6)))
    # How many recent days are re-fetched every time (late and corrected readings)
    helen_fetch_days: int = field(default_factory=lambda: min(366, max(2, _int("HELEN_FETCH_DAYS", 35))))
    # History kept for last year's comparison, fetched once per start (0 = off). 730 covers
    # the comparison of the longest (366-day) range.
    helen_history_days: int = field(default_factory=lambda: min(1100, max(0, _int("HELEN_HISTORY_DAYS", 730))))

    # Day-ahead spot prices for Finland (see app/spot.py).
    # auto = ENTSO-E if ENTSOE_TOKEN is set, otherwise Elering; entsoe | elering | off
    spot_source: str = field(default_factory=lambda: _env("SPOT_SOURCE", "auto"))
    entsoe_token: str = field(default_factory=lambda: _env("ENTSOE_TOKEN"))
    # VAT added to the prices shown (Finland's general rate)
    spot_vat_pct: float = field(default_factory=lambda: _float("SPOT_VAT_PCT", 25.5))

    # May the heat pump be switched off from Lampo? Not by default: only switching on is allowed,
    # so heating cannot be stopped by accident (it can still be switched off in MELCloud/on the unit).
    allow_power_off: bool = field(default_factory=lambda: _bool("ALLOW_POWER_OFF", False))

    # Safety limits for control commands
    zone_min: float = field(default_factory=lambda: _float("ZONE_MIN", 10.0))
    zone_max: float = field(default_factory=lambda: _float("ZONE_MAX", 28.0))
    tank_min: float = field(default_factory=lambda: _float("TANK_MIN", 40.0))
    tank_max: float = field(default_factory=lambda: _float("TANK_MAX", 60.0))

    # Built Vue frontend (npm run build)
    frontend_dist: Path = field(default_factory=lambda: Path(_env(
        "FRONTEND_DIST", str(Path(__file__).resolve().parents[2] / "frontend" / "dist"))))


def get_settings() -> Settings:
    return Settings()
