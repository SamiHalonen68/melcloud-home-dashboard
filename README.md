# Lampo – a home heating dashboard: heat pump, house sensors and electricity in one place

Lampo ("warmth" in Finnish) is a small self-hosted system that brings three things together
in one web app, phone app and smartwatch tile:

- **Mitsubishi Electric air-to-water heat pump** via **MELCloud Home** – live status,
  set-point control, history and alerts.
- **House temperature and humidity sensors** – TFA WeatherHub / Mobile Alerts sensors
  around the house (rooms, floor heating, outdoors), with their own history and alerts.
- **Electricity consumption from Helen** – daily consumption from the Finnish electricity
  company Helen (Oma Helen), shown next to the heating data.

The server polls all sources, stores the history in MySQL, evaluates alert rules and pushes
notifications to the phone.

> ⚠️ **Disclaimer.** This is an independent hobby project. It is **not affiliated with,
> endorsed by or supported by** Mitsubishi Electric, Helen Oy or Mobile Alerts / TFA.
> It talks to **unofficial, reverse-engineered APIs** that can change or stop working at any
> time. Use it at your own risk and in accordance with the terms of the services you
> connect to. The software is provided as-is, without warranty (see [LICENSE](LICENSE)).

**Language:** the web, phone and watch UIs are in Finnish (including alert messages and
server errors shown to the user). The code, comments, settings template, logs and script
output are in English.

## Features

- **Web app** (Vue 3): live status, zone and hot-water set points, forced hot water,
  history charts, alerts, alert rule editor, daily electricity consumption.
- **Android app** (Kotlin, Jetpack Compose): status and controls, alerts with push
  notifications (FCM), electricity tab with spot prices.
- **Wear OS app and tile** (Galaxy Watch): room and hot-water temperatures with set-point
  controls, outdoor temperature, yesterday's electricity consumption, today's spot prices
  (now, average, cheapest and most expensive with times), alerts.
- **Alert engine:** thresholds with duration and hysteresis, "set point changed elsewhere"
  detection, device errors, connection loss; notifications via ntfy and/or FCM.
- **External sensors:** TFA WeatherHub / Mobile Alerts sensors (temperature, humidity),
  optionally used as the outdoor temperature.
- **Electricity consumption:** daily consumption from the Finnish electricity company
  Helen (Oma Helen).
- **Electricity spot prices:** Finnish day-ahead prices for today and tomorrow
  (15-minute periods) from ENTSO-E, or from Elering without an API key.
- **Safety limits enforced on the server**; switching the heat pump off is disabled by
  default.

## Architecture

```
[Android app] ───┐                                    ┌─ MySQL: readings, alerts, rules, energy
[Wear OS app] ───┼─ HTTPS ─> nginx /lampo/ ─> FastAPI ┼─ MELCloud Home ─> heat pump
[Browser/Vue 3] ─┘         (static frontend)          ├─ Mobile Alerts cloud (WeatherHub sensors)
                                                      ├─ Oma Helen (daily electricity consumption)
                                                      ├─ ENTSO-E / Elering (spot prices)
                                                      └─ ntfy / Firebase Cloud Messaging (push)
```

- **Backend** (`backend/`): FastAPI + MySQL. Polls MELCloud Home every minute, stores
  readings, runs the alert rules and forwards control commands.
- **Frontend** (`frontend/`): Vue 3 + Vite. In production nginx serves the built files.
- **Mobile** (`android/`): phone app, Wear OS app and a shared data module.
  See [android/README.md](android/README.md).
- **Access:** the backend listens on `127.0.0.1` only. It is exposed through nginx at
  `https://<server>/lampo/`, and everything except login requires a token obtained with the
  app password. Alternatively keep it off the internet behind Tailscale
  (see [Alternative: Tailscale only](#alternative-tailscale-only)).

> The MELCloud Home API is unofficial. The connection uses the reverse-engineered
> `pymelcloudhome` library. All MELCloud code lives in one file
> (`backend/app/melcloud.py`, key names in `app/core/normalize.py`), so a changed API only
> needs changes there. **Test the connection with the `dump_raw` tool** (step 5) before
> anything else.

---

## Try it locally (simulated heat pump)

With `MELCLOUD_BACKEND=fake` the backend uses a simulated heat pump and never touches a
real device – useful for frontend and app development.

```bash
cd backend && python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
export MELCLOUD_BACKEND=fake SECRET_KEY=dev DATABASE_URL='mysql+pymysql://lampo:...@127.0.0.1/lampo_dev?charset=utf8mb4'
export APP_PASSWORD_HASH=$(python -c "from app.core.security import hash_password; print(hash_password('dev-password-123'))")
uvicorn app.main:app --ws none --reload  # API on port 8000

cd ../frontend && npm install && npm run dev    # http://localhost:5173, /api is proxied to port 8000
```

On Windows, settings are read from `backend/lampo.env` (template `lampo.env.example`; the
file is git-ignored):

```powershell
cd backend
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
cd ..
powershell -ExecutionPolicy Bypass -File windows\run-backend.ps1 -Reload   # http://127.0.0.1:8000
powershell -ExecutionPolicy Bypass -File windows\dump-raw.ps1              # MELCloud connection test
cd frontend; npm install; npm run dev                                      # http://localhost:5173
```

Do not run a local backend against the real device while production is running, so two
servers don't poll and control the same heat pump.

---

## Installation on Ubuntu 24.04 (nginx, sub-path `/lampo/`)

Result:

| Path | Contents |
|---|---|
| `/var/www/lampo-frontend/` | built Vue app (contents of `frontend/dist`), served by nginx |
| `/var/www/lampo-backend/` | contents of `backend/` plus `venv/`, runs as user `lampo` |
| `/etc/lampo/lampo.env` | settings and secrets (root:lampo, 640) |
| `/etc/lampo/deploy.env` | settings for `lampo-deploy` (repository URL) |
| `/var/lib/lampo/` | home of the `lampo` user (Chrome needs a writable home) |

The nginx document root is `/var/www/html`, so the backend code is not exposed even though
it lives under `/var/www`. The guide assumes nginx already serves an HTTPS site
(e.g. with certbot).

### 1. Packages and swap

```bash
sudo apt update
sudo apt install -y python3-venv python3-pip mysql-server nginx wget
```

On a small server (1 GiB RAM) add swap, because the MELCloud login briefly starts a
headless Chrome:

```bash
sudo fallocate -l 1G /swapfile && sudo chmod 600 /swapfile
sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
```

### 2. Google Chrome (for the MELCloud login)

`pymelcloudhome` logs in to MELCloud with a headless browser (pyppeteer). Use Google
Chrome: Ubuntu 24.04's `chromium` is a snap whose sandboxing breaks pyppeteer's temporary
profiles, and pyppeteer's own Chromium download is outdated.

```bash
wget -O /tmp/chrome.deb https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb
sudo apt install -y /tmp/chrome.deb && rm /tmp/chrome.deb
google-chrome --version
```

The package adds Google's apt repository, so Chrome is updated with `apt upgrade`.

### 3. User and backend

```bash
sudo useradd --system --create-home --home-dir /var/lib/lampo --shell /usr/sbin/nologin lampo

sudo mkdir -p /var/www/lampo-backend
sudo cp -r backend/. /var/www/lampo-backend/
sudo chown -R lampo:lampo /var/www/lampo-backend && sudo chmod 750 /var/www/lampo-backend

cd /tmp
sudo -u lampo python3 -m venv /var/www/lampo-backend/venv
sudo -u lampo /var/www/lampo-backend/venv/bin/pip install -r /var/www/lampo-backend/requirements.txt
sudo -u lampo bash -c 'cd /var/www/lampo-backend && venv/bin/python -m pytest -q -p no:cacheprovider'
```

### 4. MySQL

Change the password in `deploy/setup_mysql.sql` (or a copy of it) and use the same password
in `DATABASE_URL`.

```bash
sudo mysql < deploy/setup_mysql.sql
```

Tables are created automatically on first start; the schema is documented in
`backend/schema.sql`. All timestamps are stored in UTC.

### 5. Settings and MELCloud connection test ⭐

```bash
sudo mkdir -p /etc/lampo
sudo cp /var/www/lampo-backend/lampo.env.example /etc/lampo/lampo.env
sudo chown root:lampo /etc/lampo/lampo.env && sudo chmod 640 /etc/lampo/lampo.env

# Generate the app password hash, SECRET_KEY and a random ntfy topic:
cd /var/www/lampo-backend && sudo -u lampo venv/bin/python -m app.tools.hash_password
sudo nano /etc/lampo/lampo.env
```

Fill in at least:

```
MELCLOUD_EMAIL=...
MELCLOUD_PASSWORD=...
MELCLOUD_CHROMIUM_PATH=/usr/bin/google-chrome
DATABASE_URL=mysql+pymysql://lampo:<password>@127.0.0.1:3306/lampo?charset=utf8mb4
APP_PASSWORD_HASH=...      # from hash_password
SECRET_KEY=...             # from hash_password
FRONTEND_DIST=/var/www/lampo-frontend
```

All settings are documented in [backend/lampo.env.example](backend/lampo.env.example).

**Test the MELCloud connection** (no database needed):

```bash
sudo -u lampo bash -c 'set -a; source /etc/lampo/lampo.env; set +a;
  cd /var/www/lampo-backend && venv/bin/python -m app.tools.dump_raw'
```

The output shows MELCloud's raw data first and then the normalized state. If a field stays
empty (the script lists them), find the right key in the raw data and add it to the
`KEYMAP` table in `app/core/normalize.py`. An empty `error_code` is normal when the device
has no error.

If **login fails**:

- `User does not exist.` means the e-mail has no MELCloud **Home** account. The old
  MELCloud (app.melcloud.com) is a different service with different credentials.
- If MELCloud Home has changed its login, update the library
  (`pip install -U pymelcloudhome`) or swap the implementation in `app/melcloud.py` for
  another library. Nothing else needs to change as long as the class keeps its `fetch()`
  and `set_*()` methods.

### 6. systemd service

```bash
sudo cp deploy/lampo.service /etc/systemd/system/
sudo mkdir -p /etc/systemd/system/lampo.service.d
sudo cp deploy/lampo-www.override.conf /etc/systemd/system/lampo.service.d/override.conf
sudo systemctl daemon-reload
sudo systemctl enable --now lampo
journalctl -u lampo -f              # logs
curl http://127.0.0.1:8000/api/health
```

`lampo-www.override.conf` sets the working directory to `/var/www/lampo-backend` and adds
`--root-path /lampo` to uvicorn so that `/lampo/api/docs` resolves correctly.

### 7. Frontend

Build the frontend for the sub-path (Node 18+). With `lampo-deploy` (below) this happens on
the server; to build by hand:

```bash
cd frontend
npm install
VITE_BASE=/lampo/ npm run build          # PowerShell: $env:VITE_BASE='/lampo/'; npm run build
sudo mkdir -p /var/www/lampo-frontend
sudo cp -r dist/. /var/www/lampo-frontend/
sudo chmod -R a+rX /var/www/lampo-frontend
```

Without `VITE_BASE` the build assumes the root path `/`, the assets are not found under the
sub-path and the page stays blank.

### 8. nginx

```bash
sudo cp deploy/nginx-lampo.conf /etc/nginx/snippets/lampo.conf
sudo cp deploy/nginx-lampo-proxy.conf /etc/nginx/snippets/lampo-proxy.conf
sudo cp deploy/nginx-lampo-ratelimit.conf /etc/nginx/conf.d/lampo-ratelimit.conf
```

Add this line to the HTTPS site's `server { listen 443 ssl; ... }` block:

```nginx
    include snippets/lampo.conf;
```

```bash
sudo nginx -t && sudo systemctl reload nginx
```

The snippet serves the frontend at `/lampo/`, proxies `/lampo/api/` to the backend
(`127.0.0.1:8000/api/`) and limits login attempts to 10 per minute per IP. The app adds its
own limit: five failed attempts lock the login for 15 minutes.

`https://<server>/lampo/` now works in the browser and in the Android app.

### 9. Push notifications with ntfy

1. Install the **ntfy** app on the phone (Google Play or F-Droid).
2. Add `NTFY_TOPIC=lampo-...` from the `hash_password` output to `/etc/lampo/lampo.env`.
3. Subscribe to the same topic in the ntfy app.
4. Restart the service: `sudo systemctl restart lampo`.

On the public `ntfy.sh` server the topic name acts as a password, so keep it long and
random. For a fully self-hosted setup, run your own ntfy server and use a token
(`NTFY_URL`, `NTFY_TOKEN`).

### 10. Push notifications to the Android app (FCM)

Firebase is used only as a transport; the project needs just Cloud Messaging. The server
calls the FCM HTTP v1 API directly with a service account key, so no Firebase libraries are
needed on the server. ntfy and FCM can be used at the same time.

1. In the Firebase console, create a project (Analytics not needed) and add an Android app
   with the same package name as the app's `applicationId`. Download `google-services.json`
   into the Android project (see [android/README.md](android/README.md)).
2. **Project settings → Service accounts → Generate new private key.** Copy the JSON to the
   server (never to git):
   ```bash
   sudo install -o root -g lampo -m 640 key.json /etc/lampo/fcm-service-account.json
   ```
3. Add `FCM_SERVICE_ACCOUNT_FILE=/etc/lampo/fcm-service-account.json` to
   `/etc/lampo/lampo.env` and restart the service.
4. The app registers its token (`POST /api/push/register`). Test with `POST /api/push/test`.

Notifications use the Android channels `alerts_critical`, `alerts_warning`, `alerts_info`
and `alerts_resolved`, so sounds can be configured per severity. Critical alerts and
warnings are sent with high priority, and an "alert resolved" notification replaces the
original one on the phone. Expired tokens are removed automatically.

### 11. External sensors: TFA WeatherHub / Mobile Alerts

WeatherHub sensors upload their measurements to the Mobile Alerts cloud, from which Lampo
reads them through a public API using only the device ID (shown in the WeatherHub app). The
ID effectively works as a read key, so it belongs in `lampo.env`, not in git.

```
MOBILE_ALERTS_SENSORS=0123456789AB=Living room|t2:Outdoor;0123456789CD=Floor|t2:Floor;0123456789EF=Hallway
OUTDOOR_SENSOR=0123456789AB:t2
```

- Channels: `t1`–`t4` temperatures (°C), `h` humidity (%). `|t2:Outdoor` names a channel.
- `OUTDOOR_SENSOR` replaces the heat pump's outdoor temperature (MELCloud Home always
  reports 0). If the sensor reading is older than `SENSOR_STALE_AFTER_MIN` (default 30 min),
  the outdoor temperature is left empty instead of using a stale value.
- Sensors are fetched every `MOBILE_ALERTS_INTERVAL_S` (default 180 s, minimum 60). The
  sensors themselves send roughly every 7 minutes; each measurement is stored once
  (`sensor_readings`).
- Sensors are shown in the status views (web and Android) with low-battery and staleness
  markers, have their own history charts, and can have threshold alert rules
  (e.g. "Floor > 28 °C"). Stale readings never trigger alerts.

### 12. Electricity consumption: Oma Helen

Lampo fetches daily electricity consumption from Oma Helen (customers of the Finnish
electricity company Helen) through an unofficial API (library `oma-helen-cli`). Without
credentials the feature is disabled.

```
HELEN_USERNAME=oma-helen-username
HELEN_PASSWORD='password'
```

- Login with the Oma Helen username and password (bank ID login is not supported).
- Helen publishes readings with about a one-day delay; the latest day is yesterday. Data is
  fetched every `HELEN_INTERVAL_H` (default 6 h), and each fetch re-reads the last
  `HELEN_FETCH_DAYS` days (default 35) so late and corrected readings are updated
  (`energy_daily`).
- Last year's comparison: the consumption chart marks each day's consumption 52 weeks earlier
  (same weekday). The history is back-filled once per service start; `HELEN_HISTORY_DAYS`
  (default 730, `0` = off) sets how far back, and only days missing from the database are fetched.
- `POST /api/energy/refresh` fetches immediately; `GET /api/energy/daily?days=30` returns the days.
- If Helen changes its API, fetching may stop until the library is updated. Errors are shown
  on the electricity page and in the service log.

### 13. Electricity spot prices

The electricity page shows Finland's day-ahead spot prices for today and tomorrow in c/kWh
including VAT. This works out of the box with the keyless Elering API; for the official
source, get a free ENTSO-E token:

1. Register at <https://transparency.entsoe.eu>.
2. E-mail `transparency@entsoe.eu` with the subject "Restful API access" and your account's
   e-mail address in the message.
3. When access is granted, generate the token under *My Account Settings* and add it:

```
ENTSOE_TOKEN=xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx
```

- `SPOT_SOURCE=auto` (default) uses ENTSO-E when a token is set, otherwise Elering;
  `entsoe`, `elering` or `off` choose the preferred source explicitly.
- The other source is a fallback: if the preferred one fails, the same fetch is made from the
  other one (ENTSO-E only when a token is set). The electricity page shows when the fallback
  was used.
- Both sources give the market price in €/MWh without VAT; `SPOT_VAT_PCT` (default 25.5) is
  added to positive prices only. Contract margins and transfer fees are not included.
- Prices for yesterday, today and tomorrow are stored in `spot_prices`. Tomorrow's prices are
  published around 14:00 Finnish time; until they arrive, Lampo checks every 15 minutes from
  13:15, otherwise a few times a day.
- `GET /api/spot/prices?days=2` returns the prices grouped by day; `POST /api/spot/refresh`
  fetches immediately.

### Alternative: Tailscale only

If you don't want the service on the internet at all, skip the nginx step and build the
frontend without `VITE_BASE`. The backend then serves the frontend itself
(`FRONTEND_DIST`). Remove `--root-path /lampo` from the override file and publish the
service only to your own Tailscale network:

```bash
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up
sudo tailscale serve --bg 8000      # https://<machine>.<tailnet>.ts.net
```

Enable **MagicDNS** and **HTTPS Certificates** in the Tailscale admin console.

---

## Updating: `lampo-deploy`

`deploy/lampo-deploy.sh` updates production from git in one command: fetch → pip install →
tests → frontend build → file swap → service restart → health check. If fetching, tests or
the build fail, production is left untouched.

One-time setup on the server:

```bash
sudo bash deploy/setup-deploy.sh <admin-user> https://github.com/<you>/<repo>.git
```

This writes the repository URL to `/etc/lampo/deploy.env`, installs
`/usr/local/bin/lampo-deploy` and allows the admin user to run only that command with sudo
without a password. A public repository can be fetched over HTTPS; for a private one use an
SSH URL and add the generated deploy key (printed by the script) to the repository as a
read-only deploy key.

```bash
sudo lampo-deploy            # latest main
sudo lampo-deploy <ref>      # a specific branch, tag or commit
```

Optional overrides in `/etc/lampo/deploy.env`: `LAMPO_SRC`, `LAMPO_BACKEND`,
`LAMPO_FRONTEND`, `LAMPO_VITE_BASE`, `LAMPO_HEALTH`.

## Changing the app password

```bash
cd /var/www/lampo-backend
sudo -u lampo venv/bin/python -m app.tools.hash_password
sudo nano /etc/lampo/lampo.env      # replace APP_PASSWORD_HASH and SECRET_KEY
sudo systemctl restart lampo
```

Tokens don't depend on the password. Changing only `APP_PASSWORD_HASH` keeps logged-in
devices signed in until their token expires (`TOKEN_TTL_DAYS`, default 30). Changing
`SECRET_KEY` signs everyone out immediately.

---

## Alerts

Rules are stored in MySQL and edited on the *Säännöt* (Rules) page of the web UI. An empty
database gets these default rules:

| Rule | Type | Default |
|---|---|---|
| Set point changed elsewhere | `change` | zone 1, external changes only |
| Room too cold | `below` | < 19 °C for 15 min |
| Room too warm | `above` | > 24 °C for 15 min |
| Hot water running out | `below` | < 40 °C for 2 min, hysteresis 3 °C |
| Device error | `error` | the device reports an error code |
| No connection to MELCloud | `offline` | no data for 15 min |

**How "someone changed it at the thermostat" is detected:** every command sent by this
server is logged in the `commands` table. When the set point changes and the server has
not set that value itself within the last 10 minutes, the change came from elsewhere: the
room thermostat, the MELCloud Home app or MELCloud's own schedule.

**Duration and hysteresis** prevent noise. "Below 19 °C for 15 minutes" ignores short dips,
and an alert clears only when the value is back past the threshold plus the hysteresis.
Separate notifications are sent when an alert starts and when it ends (`NOTIFY_RESOLVED`).

**Latency:** MELCloud updates through the cloud, typically with a 30–90 second delay. The
server polls every minute and additionally 15 and 45 seconds after each command, so alerts
usually arrive within 1–2 minutes plus the rule's duration. After a change the UI shows
"odottaa vahvistusta…" (waiting for confirmation) until MELCloud reports the new value.

---

## API

Everything is REST/JSON. Behind nginx the API root is `https://<server>/lampo/api`.
Interactive documentation is at `https://<server>/lampo/api/docs`
(OpenAPI: `/lampo/api/openapi.json`).

```
POST /api/auth/login              {"password": "...", "client": "android"}  -> {"token", "expires_in"}
GET  /api/health                  (public) {"ok", "last_poll"}
GET  /api/status                  devices, zones, hot water, sensors, unacknowledged alerts
GET  /api/devices/{id}/history?hours=24
POST /api/devices/{id}/zones/{1|2}/target   {"temperature": 21.5}
POST /api/devices/{id}/tank/target          {"temperature": 50}
POST /api/devices/{id}/forced-hot-water     {"enabled": true}
POST /api/devices/{id}/power                {"enabled": true}
POST /api/refresh                           fetch from MELCloud immediately
GET  /api/alerts?active=true
POST /api/alerts/ack                        {"ids": [1,2]}   (empty = all)
GET|POST|PUT|DELETE /api/rules[/{id}]
GET  /api/rules/meta                        rule types, severities, metrics
GET  /api/debug/raw                         raw MELCloud data
GET  /api/sensors                           WeatherHub sensors (also in /api/status -> "sensors")
GET  /api/sensors/{id}/history?hours=24     sensor history (t1–t4, h)
GET  /api/energy/daily?days=30              daily electricity consumption (Oma Helen)
POST /api/energy/refresh                    fetch from Oma Helen immediately
GET  /api/spot/prices?days=2                spot prices from today on, c/kWh incl. VAT
POST /api/spot/refresh                      fetch spot prices immediately
POST /api/push/register                     {"token": "<FCM token>", "platform": "android", "name": "Pixel 8"}
POST /api/push/unregister                   {"token": "<FCM token>"}
GET  /api/push/devices                      registered devices (token tail only)
POST /api/push/test                         test notification to all devices -> {"ok", "sent", "gone", "error"}
```

Send the token in every request as `Authorization: Bearer <token>`. Tokens are valid for
`TOKEN_TTL_DAYS` days (default 30). To revoke all tokens (e.g. a lost phone), change
`SECRET_KEY` and restart. Commands are logged with the client that sent them
(`web`/`android`).

Safety limits (`ZONE_MIN/MAX`, `TANK_MIN/MAX`) are enforced on the server, so a bug in a
client cannot set dangerous values. For the same reason **switching the heat pump off is
disabled by default** (`ALLOW_POWER_OFF=false`): `POST /power` only accepts
`{"enabled": true}`, and the UIs show only the state for a running unit. It can still be
switched off from the MELCloud app or the unit itself.

---

## Development notes

### Tests

Alert engine, normalization, authentication, sensors, energy and spot price fetching and the service flow:

```bash
cd backend && pytest
```

### Windows tips

- **Smart App Control** may block unsigned Python extensions. If the backend fails with
  *"An Application Control policy has blocked this file"* in SQLAlchemy, install it as pure
  Python:
  `$env:DISABLE_SQLALCHEMY_CEXT='1'; .venv\Scripts\pip install --force-reinstall --no-deps --no-binary sqlalchemy sqlalchemy`
- **Real MELCloud on Windows:** set `MELCLOUD_CHROMIUM_PATH` to an installed Chrome, e.g.
  `C:\Program Files\Google\Chrome\Application\chrome.exe`, and don't use `-Reload`.

### Repository layout

```
backend/app/
  core/            pure Python, testable without a database
    models.py      DeviceSnapshot, ZoneState
    normalize.py   MELCloud raw data -> DeviceSnapshot (KEYMAP)
    alerts.py      alert engine + default rules
    security.py    password, tokens, login rate limiting
  melcloud.py      MELCloud Home connection + simulated device
  sensors.py       Mobile Alerts / WeatherHub sensors
  energy.py        Oma Helen daily electricity consumption
  spot.py          spot prices (ENTSO-E / Elering)
  service.py       polling, alert evaluation, commands
  db.py            MySQL (SQLAlchemy)
  notify.py        ntfy and FCM notifications
  api.py           REST API
  main.py          FastAPI app, optionally serves the frontend
  tools/           hash_password, dump_raw, dump_context (full MELCloud data, masked), helen_test
frontend/src/      Vue 3: views/ (status, history, electricity, alerts, rules), components/
android/           phone app, Wear OS app, shared core module
deploy/            systemd unit and override, nginx snippets, MySQL setup, lampo-deploy
windows/           development scripts: env loading, backend, connection test
```

### Known workarounds (`app/melcloud.py`)

- `pymelcloudhome` 0.3.x tries to parse MELCloud's empty `200 OK` response as JSON and
  raises even though the command succeeded. The adapter treats any 2xx status as success.
- Chrome keeps writing to its profile directory after closing, which makes pyppeteer's
  temporary-directory cleanup fail and takes the login down with it. The adapter ignores
  cleanup errors and removes `pyppeteer_chrome_profile_*` directories older than an hour
  itself.

These workarounds can be removed if the library fixes the issues.

---

## Acknowledgments

Lampo builds on these projects. They are installed by pip, npm and Gradle and are not
bundled in this repository, except for the Gradle wrapper (`android/gradlew`,
`android/gradlew.bat` and `android/gradle/wrapper/`, Apache-2.0):

| Project | Used for | License |
|---|---|---|
| [pymelcloudhome](https://pypi.org/project/pymelcloudhome/) | MELCloud Home connection | MIT |
| [oma-helen-cli](https://github.com/carohauta/oma-helen-cli) | Oma Helen electricity data | MIT |
| [FastAPI](https://fastapi.tiangolo.com/), [Uvicorn](https://www.uvicorn.org/) | REST API and server | MIT, BSD-3-Clause |
| [SQLAlchemy](https://www.sqlalchemy.org/), [PyMySQL](https://github.com/PyMySQL/PyMySQL) | Database | MIT |
| [cryptography](https://cryptography.io/) | MySQL authentication, signing FCM requests | Apache-2.0 OR BSD-3-Clause |
| [tzdata](https://pypi.org/project/tzdata/) | Time zone data on Windows | Apache-2.0 |
| [pytest](https://pytest.org/) | Backend tests | MIT |
| [Vue](https://vuejs.org/), [Vue Router](https://router.vuejs.org/), [Vite](https://vite.dev/) | Web frontend | MIT |
| Jetpack Compose, AndroidX, Wear OS libraries | Android and Wear OS apps | Apache-2.0 |
| [Retrofit](https://square.github.io/retrofit/), [OkHttp](https://square.github.io/okhttp/), kotlinx.serialization, kotlinx.coroutines | Android networking and concurrency | Apache-2.0 |
| Google Play services (Wearable Data Layer) | Session sync from phone to watch | Android Software Development Kit License (not open source) |
| Firebase Cloud Messaging | Push notifications | Apache-2.0 (SDK) |

The Mobile Alerts REST API and ntfy are used as external services. Product and company
names are trademarks of their respective owners.

## Contributions

This is a personal project published as a portfolio piece. Feel free to fork it and adapt it
for your own use under the MIT license, but **pull requests and issues are not accepted**.

## License

[MIT](LICENSE) © 2026 Sami Halonen
