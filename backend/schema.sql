-- Lampo: database schema (MySQL 8).
-- The app creates the tables itself on first start (SQLAlchemy create_all);
-- this file is for review and manual use. All timestamps are in UTC.

CREATE TABLE IF NOT EXISTS readings (
  id               BIGINT AUTO_INCREMENT PRIMARY KEY,
  device_id        VARCHAR(64)  NOT NULL,
  ts               DATETIME(3)  NOT NULL,
  zone1_room       FLOAT NULL,
  zone1_target     FLOAT NULL,
  zone2_room       FLOAT NULL,
  zone2_target     FLOAT NULL,
  tank_temp        FLOAT NULL,
  tank_target      FLOAT NULL,
  outdoor_temp     FLOAT NULL,
  power            BOOLEAN NULL,
  forced_hot_water BOOLEAN NULL,
  operation_status VARCHAR(32) NULL,
  error_code       VARCHAR(16) NULL,
  INDEX ix_readings_device_ts (device_id, ts),
  INDEX ix_readings_ts (ts)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS alert_rules (
  id             INT AUTO_INCREMENT PRIMARY KEY,
  name           VARCHAR(120) NOT NULL,
  type           VARCHAR(16)  NOT NULL,      -- below | above | change | error | offline
  metric         VARCHAR(40)  NULL,          -- e.g. zone1.room_temp, tank.temp
  threshold      FLOAT NULL,                 -- threshold (offline: minutes)
  hysteresis     FLOAT NOT NULL DEFAULT 0.5,
  min_duration_s INT   NOT NULL DEFAULT 0,
  external_only  BOOLEAN NOT NULL DEFAULT TRUE,
  cooldown_s     INT   NOT NULL DEFAULT 0,
  severity       VARCHAR(16) NOT NULL DEFAULT 'warning',
  enabled        BOOLEAN NOT NULL DEFAULT TRUE,
  device_id      VARCHAR(64) NULL            -- NULL = all devices
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS alerts (
  id           BIGINT AUTO_INCREMENT PRIMARY KEY,
  rule_id      INT NULL,
  rule_name    VARCHAR(120) NOT NULL,
  device_id    VARCHAR(64)  NOT NULL,
  severity     VARCHAR(16)  NOT NULL,
  message      VARCHAR(500) NOT NULL,
  value        VARCHAR(64)  NULL,
  ts_triggered DATETIME(3)  NOT NULL,
  ts_resolved  DATETIME(3)  NULL,
  stateful     BOOLEAN NOT NULL DEFAULT TRUE,   -- FALSE = one-off notification (change)
  acknowledged BOOLEAN NOT NULL DEFAULT FALSE,
  INDEX ix_alerts_rule_id (rule_id),
  INDEX ix_alerts_ts_triggered (ts_triggered),
  CONSTRAINT fk_alerts_rule FOREIGN KEY (rule_id) REFERENCES alert_rules(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS sensor_readings (  -- Mobile Alerts / TFA WeatherHub sensors
  id          BIGINT AUTO_INCREMENT PRIMARY KEY,
  sensor_id   VARCHAR(32) NOT NULL,
  ts          DATETIME(3) NOT NULL,           -- measurement time (the sensor's own)
  t1          FLOAT NULL,                     -- temperatures °C
  t2          FLOAT NULL,
  t3          FLOAT NULL,
  t4          FLOAT NULL,
  h           FLOAT NULL,                     -- humidity %
  low_battery BOOLEAN NOT NULL DEFAULT FALSE,
  UNIQUE KEY uq_sensor_readings_sensor_ts (sensor_id, ts),
  INDEX ix_sensor_readings_ts (ts)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS energy_daily (     -- daily electricity consumption (Oma Helen)
  day         DATE PRIMARY KEY,               -- calendar day in Finnish time
  kwh         FLOAT NOT NULL,
  spot_price  FLOAT NULL,                     -- spot price reported by Helen (unit unverified)
  temperature FLOAT NULL,                     -- outdoor temperature reported by Helen °C
  updated     DATETIME(3) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS spot_prices (      -- day-ahead spot prices for Finland (ENTSO-E / Elering)
  ts       DATETIME    PRIMARY KEY,           -- period start, UTC
  minutes  INT         NOT NULL,              -- period length (15 or 60)
  eur_mwh  FLOAT       NOT NULL,              -- market price without VAT
  source   VARCHAR(16) NOT NULL,
  updated  DATETIME(3) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS push_devices (     -- FCM tokens of the Android app
  id        INT AUTO_INCREMENT PRIMARY KEY,
  token     VARCHAR(512) NOT NULL UNIQUE,
  platform  VARCHAR(16)  NOT NULL DEFAULT 'android',
  name      VARCHAR(120) NULL,                -- e.g. the phone model
  created   DATETIME(3)  NOT NULL,
  last_seen DATETIME(3)  NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS commands (
  id        BIGINT AUTO_INCREMENT PRIMARY KEY,
  device_id VARCHAR(64) NOT NULL,
  ts        DATETIME(3) NOT NULL,
  metric    VARCHAR(40) NOT NULL,
  value     VARCHAR(64) NOT NULL,
  client    VARCHAR(32) NOT NULL,        -- web | android
  ok        BOOLEAN NOT NULL DEFAULT TRUE,
  error     VARCHAR(500) NULL,
  INDEX ix_commands_ts (ts)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
