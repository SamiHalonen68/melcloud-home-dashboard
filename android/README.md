# Lampo Android and Wear OS

Native apps for the Lampo server: Kotlin, Jetpack Compose and Material 3.
Package: `io.github.samihalonen68.lampo`, minSdk 26 (Android 8). The UI is in Finnish.

## Modules

| Module | Contents |
|---|---|
| `app/` | phone app |
| `wear/` | Galaxy Watch / Wear OS app and tile |
| `core/` | shared data layer: REST API, models, session (DataStore + Android Keystore) |

## Phone app

- **Login:** server address and app password. The token is stored in DataStore encrypted
  with the Android Keystore and is excluded from backups (`allowBackup=false`).
- **Status (Tila):** zones and hot water with +/- controls (sent after 1.5 s of inactivity,
  "waiting for confirmation" until MELCloud reports the new value), forced hot water, power
  with confirmation, external sensors. Refreshes every 20 s while visible.
- **Electricity (Sähkö):** daily consumption from Oma Helen for 7/30/90 days: totals, a bar
  chart (tap or drag to select a day) and a list of days.
- **Alerts (Hälytykset):** list and "acknowledge all"; the number of unacknowledged alerts
  is shown on the tab.
- **Push notifications (FCM):** the app registers its token with the server on login and
  whenever FCM rotates it; logging out unregisters it. Tapping a notification opens the
  alerts tab.

## Wear OS app

- **Login:** the phone app passes the server address and token to the watch over the
  Wear OS Data Layer (`WearSync`, path `/lampo/session`). The watch never asks for the
  password, and logging out on the phone removes the session from the watch too. The Data
  Layer requires both apps to have the same `applicationId` and the same signing key.
- **Screens:** room temperature and set point, hot water and set point, outdoor temperature,
  latest day's electricity consumption, sensors, alerts (acknowledge) and refresh. Swipe to
  go back.
- **Tile:** room temperature, set point, hot water, outdoor temperature, latest day's
  electricity consumption and unacknowledged alerts; tapping opens the app. Add it on the
  watch by swiping to the tiles → "+" → Lampo.
- The watch fetches data directly from the server (over the phone, Wi-Fi or LTE).

## Building

Open the `android/` folder in Android Studio, or from the command line (JDK 17+;
Android Studio's bundled JBR works):

```powershell
.\gradlew.bat assembleDebug        # -> app\build\outputs\apk\debug\app-debug.apk
.\gradlew.bat installDebug         # installs to a phone connected over USB
.\gradlew.bat :wear:installDebug   # installs to a connected watch
```

### Optional local settings (`android/local.properties`, not in git)

```properties
# Pre-filled server address on the login screen
lampo.serverUrl=https://example.com/lampo/
```

Without it the field is empty and the user types the address.

### Release signing (optional)

Create `android/keystore.properties` (git-ignored) pointing to your own keystore:

```properties
storeFile=lampo-release.jks
storePassword=...
keyAlias=lampo
keyPassword=...
```

Then `.\gradlew.bat :app:assembleRelease :wear:assembleRelease`. Without the file, release
builds are left unsigned. Keep a backup of the keystore: an app signed with a different key
cannot update an installed one. Phone and watch must be signed with the same key for the
Data Layer login to work.

### Installing on a Galaxy Watch

On the watch: Settings → About watch → Software → tap the software version 5 times →
Developer options → enable ADB debugging and Wireless debugging → Pair new device.

```powershell
$adb = "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe"
& $adb pair <watch-ip>:<pairing-port> <code>
& $adb connect <watch-ip>:<port>
.\gradlew.bat :wear:installDebug
```

The watch's IP address and port can change between sessions; check them on the Wireless
debugging screen.

## Enabling push notifications

1. In the Firebase console, add an Android app with the package name
   `io.github.samihalonen68.lampo` (or your own `applicationId`) and download
   `google-services.json`.
2. Copy it to `android/app/google-services.json` (git-ignored).
3. Rebuild. Without the file the app works, but FCM is disabled (the build prints a warning).
4. On the server: service account key and `FCM_SERVICE_ACCOUNT_FILE`
   (see the main README, step 10). Test with `POST /api/push/test`.

Notification channels (sounds configurable in the phone settings): critical alerts,
warnings, info, resolved alerts.

## Forking

If you publish your own build, change `applicationId` (and ideally `namespace`) in
`app/build.gradle.kts` and `wear/build.gradle.kts` to a package name you own, and register
that name in Firebase.
