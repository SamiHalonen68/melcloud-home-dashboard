"""MySQL database with SQLAlchemy 2.0 (PyMySQL driver).

The tables match schema.sql. All timestamps are stored in UTC.
All functions are synchronous; the service calls them with asyncio.to_thread().
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable, Optional

from sqlalchemy import (BigInteger, Boolean, Date, DateTime, Float, ForeignKey, Index, Integer,
                        String, UniqueConstraint, create_engine, event, select, text, update, delete)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.dialects.mysql import DATETIME as MYSQL_DATETIME
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from .core.alerts import DEFAULT_RULES, AlertEvent, Rule
from .core.models import DeviceSnapshot


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def naive_utc(dt: datetime) -> datetime:
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


# Millisecond precision in MySQL (DATETIME(3)); a plain DateTime on other databases.
TS3 = DateTime().with_variant(MYSQL_DATETIME(fsp=3), "mysql")


class Base(DeclarativeBase):
    pass


class Reading(Base):
    __tablename__ = "readings"
    __table_args__ = (Index("ix_readings_device_ts", "device_id", "ts"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    device_id: Mapped[str] = mapped_column(String(64))
    ts: Mapped[datetime] = mapped_column(TS3, index=True)
    zone1_room: Mapped[Optional[float]] = mapped_column(Float)
    zone1_target: Mapped[Optional[float]] = mapped_column(Float)
    zone2_room: Mapped[Optional[float]] = mapped_column(Float)
    zone2_target: Mapped[Optional[float]] = mapped_column(Float)
    tank_temp: Mapped[Optional[float]] = mapped_column(Float)
    tank_target: Mapped[Optional[float]] = mapped_column(Float)
    outdoor_temp: Mapped[Optional[float]] = mapped_column(Float)
    power: Mapped[Optional[bool]] = mapped_column(Boolean)
    forced_hot_water: Mapped[Optional[bool]] = mapped_column(Boolean)
    operation_status: Mapped[Optional[str]] = mapped_column(String(32))
    error_code: Mapped[Optional[str]] = mapped_column(String(16))


class AlertRuleRow(Base):
    __tablename__ = "alert_rules"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120))
    type: Mapped[str] = mapped_column(String(16))
    metric: Mapped[Optional[str]] = mapped_column(String(40))
    threshold: Mapped[Optional[float]] = mapped_column(Float)
    hysteresis: Mapped[float] = mapped_column(Float, default=0.5)
    min_duration_s: Mapped[int] = mapped_column(Integer, default=0)
    external_only: Mapped[bool] = mapped_column(Boolean, default=True)
    cooldown_s: Mapped[int] = mapped_column(Integer, default=0)
    severity: Mapped[str] = mapped_column(String(16), default="warning")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    device_id: Mapped[Optional[str]] = mapped_column(String(64))

    def to_rule(self) -> Rule:
        return Rule(id=self.id, name=self.name, type=self.type, metric=self.metric,
                    threshold=self.threshold, hysteresis=self.hysteresis,
                    min_duration_s=self.min_duration_s, external_only=self.external_only,
                    cooldown_s=self.cooldown_s, severity=self.severity,
                    enabled=self.enabled, device_id=self.device_id)

    def to_dict(self) -> dict[str, Any]:
        return {c: getattr(self, c) for c in (
            "id", "name", "type", "metric", "threshold", "hysteresis", "min_duration_s",
            "external_only", "cooldown_s", "severity", "enabled", "device_id")}


class AlertRow(Base):
    __tablename__ = "alerts"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    rule_id: Mapped[Optional[int]] = mapped_column(ForeignKey("alert_rules.id", ondelete="SET NULL"), index=True)
    rule_name: Mapped[str] = mapped_column(String(120))
    device_id: Mapped[str] = mapped_column(String(64))
    severity: Mapped[str] = mapped_column(String(16))
    message: Mapped[str] = mapped_column(String(500))
    value: Mapped[Optional[str]] = mapped_column(String(64))
    ts_triggered: Mapped[datetime] = mapped_column(TS3, index=True)
    ts_resolved: Mapped[Optional[datetime]] = mapped_column(TS3)
    stateful: Mapped[bool] = mapped_column(Boolean, default=True)   # False = one-off (change)
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False)

    def to_dict(self) -> dict[str, Any]:
        iso = lambda d: d.replace(tzinfo=timezone.utc).isoformat() if d else None  # noqa: E731
        return {"id": self.id, "rule_id": self.rule_id, "rule_name": self.rule_name,
                "device_id": self.device_id, "severity": self.severity, "message": self.message,
                "value": self.value, "ts_triggered": iso(self.ts_triggered),
                "ts_resolved": iso(self.ts_resolved), "stateful": self.stateful,
                "active": self.stateful and self.ts_resolved is None,
                "acknowledged": self.acknowledged}


class CommandRow(Base):
    __tablename__ = "commands"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    device_id: Mapped[str] = mapped_column(String(64))
    ts: Mapped[datetime] = mapped_column(TS3, index=True)
    metric: Mapped[str] = mapped_column(String(40))
    value: Mapped[str] = mapped_column(String(64))
    client: Mapped[str] = mapped_column(String(32))
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    error: Mapped[Optional[str]] = mapped_column(String(500))


class SensorReadingRow(Base):
    """A measurement from an external sensor (Mobile Alerts / WeatherHub). Each measurement (ts) is stored once."""
    __tablename__ = "sensor_readings"
    __table_args__ = (UniqueConstraint("sensor_id", "ts", name="uq_sensor_readings_sensor_ts"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    sensor_id: Mapped[str] = mapped_column(String(32))
    ts: Mapped[datetime] = mapped_column(TS3, index=True)
    t1: Mapped[Optional[float]] = mapped_column(Float)
    t2: Mapped[Optional[float]] = mapped_column(Float)
    t3: Mapped[Optional[float]] = mapped_column(Float)
    t4: Mapped[Optional[float]] = mapped_column(Float)
    h: Mapped[Optional[float]] = mapped_column(Float)
    low_battery: Mapped[bool] = mapped_column(Boolean, default=False)


SENSOR_COLUMNS = ("t1", "t2", "t3", "t4", "h")


class EnergyDayRow(Base):
    """Daily electricity consumption (Oma Helen). day is the calendar day in Finnish time."""
    __tablename__ = "energy_daily"
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    kwh: Mapped[float] = mapped_column(Float)
    spot_price: Mapped[Optional[float]] = mapped_column(Float)
    temperature: Mapped[Optional[float]] = mapped_column(Float)
    updated: Mapped[datetime] = mapped_column(TS3)


class SpotPriceRow(Base):
    """Day-ahead spot price of one market period (15 or 60 min). ts = period start in UTC."""
    __tablename__ = "spot_prices"
    ts: Mapped[datetime] = mapped_column(DateTime, primary_key=True)
    minutes: Mapped[int] = mapped_column(Integer)
    eur_mwh: Mapped[float] = mapped_column(Float)          # without VAT
    source: Mapped[str] = mapped_column(String(16))
    updated: Mapped[datetime] = mapped_column(TS3)


class PushDeviceRow(Base):
    """FCM registration of the Android app. The token rotates now and then; the app registers the new one."""
    __tablename__ = "push_devices"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    token: Mapped[str] = mapped_column(String(512), unique=True)
    platform: Mapped[str] = mapped_column(String(16), default="android")
    name: Mapped[Optional[str]] = mapped_column(String(120))
    created: Mapped[datetime] = mapped_column(TS3)
    last_seen: Mapped[datetime] = mapped_column(TS3)

    def to_dict(self) -> dict[str, Any]:
        iso = lambda d: d.replace(tzinfo=timezone.utc).isoformat() if d else None  # noqa: E731
        return {"id": self.id, "platform": self.platform, "name": self.name,
                "token_tail": self.token[-8:], "created": iso(self.created),
                "last_seen": iso(self.last_seen)}


class Database:
    def __init__(self, url: str):
        self.engine = create_engine(url, pool_pre_ping=True, pool_recycle=3600, future=True)
        if self.engine.dialect.name == "mysql":
            @event.listens_for(self.engine, "connect")
            def _utc(dbapi_conn, _):  # noqa: ANN001
                with dbapi_conn.cursor() as cur:
                    cur.execute("SET time_zone = '+00:00'")
        self.Session = sessionmaker(self.engine, expire_on_commit=False)

    def init(self) -> None:
        Base.metadata.create_all(self.engine)
        with self.Session.begin() as s:
            if s.scalar(select(AlertRuleRow.id).limit(1)) is None:
                for r in DEFAULT_RULES:
                    s.add(AlertRuleRow(**r))

    # -- readings ----------------------------------------------------------
    def save_reading(self, snap: DeviceSnapshot) -> None:
        z1, z2 = snap.zone(1), snap.zone(2)
        with self.Session.begin() as s:
            s.add(Reading(
                device_id=snap.device_id, ts=naive_utc(snap.ts),
                zone1_room=z1.room_temp if z1 else None, zone1_target=z1.target_temp if z1 else None,
                zone2_room=z2.room_temp if z2 else None, zone2_target=z2.target_temp if z2 else None,
                tank_temp=snap.tank_temp, tank_target=snap.tank_target, outdoor_temp=snap.outdoor_temp,
                power=snap.power, forced_hot_water=snap.forced_hot_water,
                operation_status=snap.operation_status, error_code=snap.error_code))

    def history(self, device_id: str, hours: float, max_points: int = 1000) -> list[dict[str, Any]]:
        since = utcnow() - timedelta(hours=hours)
        bucket = max(60, int(hours * 3600 / max_points))
        cols = ["zone1_room", "zone1_target", "zone2_room", "zone2_target",
                "tank_temp", "tank_target", "outdoor_temp"]
        avg = ", ".join(f"ROUND(AVG({c}), 1) AS {c}" for c in cols)
        sql = text(f"""
            SELECT FROM_UNIXTIME(FLOOR(UNIX_TIMESTAMP(ts) / :b) * :b) AS t, {avg}
            FROM readings
            WHERE device_id = :d AND ts >= :since
            GROUP BY t
            ORDER BY t""")
        with self.Session() as s:
            rows = s.execute(sql, {"b": bucket, "d": device_id, "since": since}).mappings().all()
        return [{"ts": r["t"].replace(tzinfo=timezone.utc).isoformat(), **{c: r[c] for c in cols}} for r in rows]

    def purge_old_readings(self, days: int) -> int:
        cutoff = utcnow() - timedelta(days=days)
        with self.Session.begin() as s:
            n = s.execute(delete(Reading).where(Reading.ts < cutoff)).rowcount or 0
            n += s.execute(delete(SensorReadingRow).where(SensorReadingRow.ts < cutoff)).rowcount or 0
            return n

    # -- external sensors (WeatherHub) -------------------------------------
    def save_sensor_reading(self, r: Any) -> bool:
        """r: sensors.SensorReading. Returns False if the same measurement was already stored."""
        try:
            with self.Session.begin() as s:
                s.add(SensorReadingRow(sensor_id=r.sensor_id, ts=naive_utc(r.ts), low_battery=r.low_battery,
                                       **{c: r.values.get(c) for c in SENSOR_COLUMNS}))
            return True
        except IntegrityError:
            return False

    def sensor_history(self, sensor_id: str, hours: float, max_points: int = 1000) -> list[dict[str, Any]]:
        since = utcnow() - timedelta(hours=hours)
        bucket = max(60, int(hours * 3600 / max_points))
        avg = ", ".join(f"ROUND(AVG({c}), 1) AS {c}" for c in SENSOR_COLUMNS)
        sql = text(f"""
            SELECT FROM_UNIXTIME(FLOOR(UNIX_TIMESTAMP(ts) / :b) * :b) AS t, {avg}
            FROM sensor_readings
            WHERE sensor_id = :d AND ts >= :since
            GROUP BY t
            ORDER BY t""")
        with self.Session() as s:
            rows = s.execute(sql, {"b": bucket, "d": sensor_id, "since": since}).mappings().all()
        return [{"ts": r["t"].replace(tzinfo=timezone.utc).isoformat(), **{c: r[c] for c in SENSOR_COLUMNS}}
                for r in rows]

    # -- electricity consumption (Oma Helen) -------------------------------
    def save_energy_days(self, days: Iterable[Any]) -> None:
        """days: energy.DailyEnergy objects. An existing day is updated (Helen corrects readings)."""
        now = utcnow()
        with self.Session.begin() as s:
            for d in days:
                s.merge(EnergyDayRow(day=d.day, kwh=d.kwh, spot_price=d.spot_price,
                                     temperature=d.temperature, updated=now))

    def energy_days(self, start: date, end: date) -> list[Any]:
        from .energy import DailyEnergy
        with self.Session() as s:
            rows = s.scalars(select(EnergyDayRow)
                             .where(EnergyDayRow.day >= start, EnergyDayRow.day <= end)
                             .order_by(EnergyDayRow.day))
            return [DailyEnergy(r.day, r.kwh, r.spot_price, r.temperature) for r in rows]

    # -- spot prices -------------------------------------------------------
    def save_spot_prices(self, prices: Iterable[Any], source: Optional[str]) -> None:
        """prices: spot.SpotPrice objects. An existing period is overwritten."""
        now = utcnow()
        with self.Session.begin() as s:
            for p in prices:
                s.merge(SpotPriceRow(ts=naive_utc(p.ts), minutes=p.minutes, eur_mwh=p.eur_mwh,
                                     source=source or "?", updated=now))

    def spot_prices(self, start: datetime, end: datetime) -> list[Any]:
        """Periods with start <= ts < end (aware datetimes), oldest first."""
        from .spot import SpotPrice
        with self.Session() as s:
            rows = s.scalars(select(SpotPriceRow)
                             .where(SpotPriceRow.ts >= naive_utc(start), SpotPriceRow.ts < naive_utc(end))
                             .order_by(SpotPriceRow.ts))
            return [SpotPrice(r.ts.replace(tzinfo=timezone.utc), r.minutes, r.eur_mwh) for r in rows]

    # -- rules -------------------------------------------------------------
    def rules(self) -> list[AlertRuleRow]:
        with self.Session() as s:
            return list(s.scalars(select(AlertRuleRow).order_by(AlertRuleRow.id)))

    def create_rule(self, data: dict[str, Any]) -> AlertRuleRow:
        with self.Session.begin() as s:
            row = AlertRuleRow(**data)
            s.add(row)
            s.flush()
            return row

    def update_rule(self, rule_id: int, data: dict[str, Any]) -> Optional[AlertRuleRow]:
        with self.Session.begin() as s:
            row = s.get(AlertRuleRow, rule_id)
            if row is None:
                return None
            for k, v in data.items():
                setattr(row, k, v)
            return row

    def delete_rule(self, rule_id: int) -> bool:
        with self.Session.begin() as s:
            row = s.get(AlertRuleRow, rule_id)
            if row is None:
                return False
            s.delete(row)
            return True

    # -- alerts ------------------------------------------------------------
    def record_event(self, ev: AlertEvent, rule_type: str) -> None:
        with self.Session.begin() as s:
            if ev.kind == "triggered":
                s.add(AlertRow(rule_id=ev.rule_id, rule_name=ev.rule_name, device_id=ev.device_id,
                               severity=ev.severity, message=ev.message,
                               value=None if ev.value is None else str(ev.value),
                               ts_triggered=naive_utc(ev.ts), stateful=rule_type != "change"))
            else:
                s.execute(update(AlertRow)
                          .where(AlertRow.rule_id == ev.rule_id, AlertRow.device_id == ev.device_id,
                                 AlertRow.stateful.is_(True), AlertRow.ts_resolved.is_(None))
                          .values(ts_resolved=naive_utc(ev.ts)))

    def resolve_rule_alerts(self, rule_id: int) -> None:
        with self.Session.begin() as s:
            s.execute(update(AlertRow)
                      .where(AlertRow.rule_id == rule_id, AlertRow.ts_resolved.is_(None))
                      .values(ts_resolved=utcnow()))

    def active_alert_keys(self) -> list[tuple[int, str]]:
        with self.Session() as s:
            rows = s.execute(select(AlertRow.rule_id, AlertRow.device_id)
                             .where(AlertRow.stateful.is_(True), AlertRow.ts_resolved.is_(None),
                                    AlertRow.rule_id.is_not(None))).all()
        return [(r[0], r[1]) for r in rows]

    def alerts(self, active_only: bool = False, limit: int = 100) -> list[AlertRow]:
        with self.Session() as s:
            q = select(AlertRow).order_by(AlertRow.ts_triggered.desc()).limit(limit)
            if active_only:
                q = q.where(AlertRow.stateful.is_(True), AlertRow.ts_resolved.is_(None))
            return list(s.scalars(q))

    def acknowledge(self, ids: Iterable[int] | None = None) -> int:
        with self.Session.begin() as s:
            q = update(AlertRow).where(AlertRow.acknowledged.is_(False))
            if ids is not None:
                q = q.where(AlertRow.id.in_(list(ids)))
            return s.execute(q.values(acknowledged=True)).rowcount or 0

    def unacknowledged_count(self) -> int:
        with self.Session() as s:
            return s.scalar(text("SELECT COUNT(*) FROM alerts WHERE acknowledged = 0")) or 0

    # -- push devices (FCM) ------------------------------------------------
    def register_push_device(self, token: str, platform: str, name: str | None) -> PushDeviceRow:
        now = utcnow()
        with self.Session.begin() as s:
            row = s.scalar(select(PushDeviceRow).where(PushDeviceRow.token == token))
            if row is None:
                row = PushDeviceRow(token=token, platform=platform, name=name, created=now, last_seen=now)
                s.add(row)
            else:
                row.platform, row.last_seen = platform, now
                if name:
                    row.name = name
            s.flush()
            return row

    def unregister_push_device(self, token: str) -> bool:
        with self.Session.begin() as s:
            return (s.execute(delete(PushDeviceRow).where(PushDeviceRow.token == token)).rowcount or 0) > 0

    def push_devices(self) -> list[PushDeviceRow]:
        with self.Session() as s:
            return list(s.scalars(select(PushDeviceRow).order_by(PushDeviceRow.id)))

    def push_tokens(self) -> list[str]:
        with self.Session() as s:
            return list(s.scalars(select(PushDeviceRow.token)))

    def remove_push_tokens(self, tokens: Iterable[str]) -> int:
        tokens = list(tokens)
        if not tokens:
            return 0
        with self.Session.begin() as s:
            return s.execute(delete(PushDeviceRow).where(PushDeviceRow.token.in_(tokens))).rowcount or 0

    # -- commands ----------------------------------------------------------
    def log_command(self, device_id: str, metric: str, value: Any, client: str,
                    ok: bool = True, error: str | None = None) -> None:
        with self.Session.begin() as s:
            s.add(CommandRow(device_id=device_id, ts=utcnow(), metric=metric, value=str(value),
                             client=client, ok=ok, error=error[:500] if error else None))

    def recent_commands(self, minutes: int = 10) -> list[CommandRow]:
        with self.Session() as s:
            return list(s.scalars(select(CommandRow)
                                  .where(CommandRow.ok.is_(True),
                                         CommandRow.ts >= utcnow() - timedelta(minutes=minutes))))
