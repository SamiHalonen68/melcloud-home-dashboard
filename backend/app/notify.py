"""Push notifications.

Channels (can be used at the same time):
  ntfy  https://ntfy.sh or your own ntfy server (NTFY_TOPIC). Needs no app of your own.
  FCM   the Android app via Firebase Cloud Messaging (FCM_SERVICE_ACCOUNT_FILE).
        Firebase is just a transport: a project with only Cloud Messaging. The server
        calls the FCM HTTP v1 API directly; no Firebase libraries are needed.
        The app registers its token at POST /api/push/register.

Security: on the public ntfy.sh the topic name acts as a password. The FCM service
account key allows sending messages to the project's apps: keep it in a file that only
root and lampo can read (/etc/lampo/, 640).
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Iterable, Optional, Protocol

from .config import Settings
from .core.alerts import AlertEvent

log = logging.getLogger("lampo.notify")

_PRIORITY = {"info": "3", "warning": "4", "critical": "5"}
_TAGS = {"info": "information_source", "warning": "warning", "critical": "rotating_light"}


class Notifier(Protocol):
    async def send(self, ev: AlertEvent) -> None: ...


class NullNotifier:
    async def send(self, ev: AlertEvent) -> None:
        log.info("Notification (not sent, no notification channels configured): %s", ev.message)


class CompositeNotifier:
    """Sends to all channels; a failure in one channel does not block the others."""

    def __init__(self, notifiers: Iterable[Notifier]):
        self.notifiers = list(notifiers)

    async def send(self, ev: AlertEvent) -> None:
        await asyncio.gather(*(n.send(ev) for n in self.notifiers), return_exceptions=True)


def _title(ev: AlertEvent) -> str:
    return ("✅ " if ev.kind == "resolved" else "") + ev.rule_name


# ---------------------------------------------------------------------------
class NtfyNotifier:
    def __init__(self, url: str, topic: str, token: str = "", click_url: str = ""):
        self.endpoint = f"{url.rstrip('/')}/{topic}"
        self.token = token
        self.click_url = click_url

    def _post(self, ev: AlertEvent) -> None:
        resolved = ev.kind == "resolved"
        headers = {
            # HTTP headers are latin-1; ntfy decodes RFC 2047 encoded titles
            "Title": _rfc2047(_title(ev)),
            "Priority": "2" if resolved else _PRIORITY.get(ev.severity, "3"),
            "Tags": "white_check_mark" if resolved else _TAGS.get(ev.severity, ""),
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if self.click_url:
            headers["Click"] = self.click_url
        req = urllib.request.Request(self.endpoint, data=ev.message.encode("utf-8"),
                                     headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=10) as resp:
            resp.read()

    async def send(self, ev: AlertEvent) -> None:
        try:
            await asyncio.to_thread(self._post, ev)
        except Exception as e:  # a failed notification must not break polling
            log.error("ntfy send failed: %s", e)


def _rfc2047(s: str) -> str:
    try:
        s.encode("latin-1")
        return s
    except UnicodeEncodeError:
        return "=?UTF-8?B?" + base64.b64encode(s.encode()).decode() + "?="


# ---------------------------------------------------------------------------
# FCM HTTP v1
# Http: (method, url, headers, body) -> (status, response_body). Replaced in tests.
Http = Callable[[str, str, dict[str, str], Optional[bytes]], tuple[int, bytes]]

FCM_SCOPE = "https://www.googleapis.com/auth/firebase.messaging"

# The Android app creates these notification channels; the user can set their sounds separately
CHANNELS = {"critical": "alerts_critical", "warning": "alerts_warning", "info": "alerts_info"}
CHANNEL_RESOLVED = "alerts_resolved"


def _urllib_http(method: str, url: str, headers: dict[str, str], body: Optional[bytes]) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def build_fcm_message(token: str, ev: AlertEvent) -> dict[str, Any]:
    """FCM v1 message. Both notification (shown by the system even when the app is closed)
    and data (lets the app open the right screen)."""
    resolved = ev.kind == "resolved"
    urgent = not resolved and ev.severity in ("warning", "critical")
    return {
        "message": {
            "token": token,
            "notification": {"title": _title(ev), "body": ev.message},
            "data": {
                "type": "alert", "kind": ev.kind, "severity": ev.severity,
                "rule_id": str(ev.rule_id), "device_id": ev.device_id,
                "ts": ev.ts.isoformat(),
            },
            "android": {
                "priority": "HIGH" if urgent else "NORMAL",
                "notification": {
                    "channel_id": CHANNEL_RESOLVED if resolved else CHANNELS.get(ev.severity, "alerts_info"),
                    "tag": f"rule-{ev.rule_id}-{ev.device_id}",   # the resolved notification replaces the triggered one
                },
            },
        }
    }


class FcmNotifier:
    def __init__(self, service_account: dict[str, Any],
                 tokens: Callable[[], list[str]],
                 remove_tokens: Callable[[list[str]], Any],
                 http: Http = _urllib_http):
        if service_account.get("type") != "service_account" or "private_key" not in service_account:
            hint = (" (this looks like the Android app's google-services.json)"
                    if "project_info" in service_account else "")
            raise ValueError("The FCM key file is not a service account key" + hint +
                             ". Download the right one: Firebase console -> Project settings -> Service accounts"
                             " -> Generate new private key")
        self.sa = service_account
        self.project_id = service_account["project_id"]
        self._tokens = tokens
        self._remove = remove_tokens
        self._http = http
        self._access_token: Optional[str] = None
        self._access_exp = 0.0
        from cryptography.hazmat.primitives import serialization
        self._key = serialization.load_pem_private_key(service_account["private_key"].encode(), password=None)

    @classmethod
    def from_file(cls, path: str, tokens: Callable[[], list[str]],
                  remove_tokens: Callable[[list[str]], Any]) -> "FcmNotifier":
        with open(path, encoding="utf-8") as f:
            return cls(json.load(f), tokens, remove_tokens)

    # -- OAuth2: service account JWT -> access token -----------------------
    def _assertion(self, now: float) -> str:
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding

        header = {"alg": "RS256", "typ": "JWT", "kid": self.sa.get("private_key_id", "")}
        claims = {"iss": self.sa["client_email"], "scope": FCM_SCOPE,
                  "aud": self.sa.get("token_uri", "https://oauth2.googleapis.com/token"),
                  "iat": int(now), "exp": int(now) + 3600}
        signing_input = f"{_b64url(json.dumps(header).encode())}.{_b64url(json.dumps(claims).encode())}"
        sig = self._key.sign(signing_input.encode(), padding.PKCS1v15(), hashes.SHA256())
        return f"{signing_input}.{_b64url(sig)}"

    def _get_access_token(self, force: bool = False) -> str:
        now = time.time()
        if not force and self._access_token and now < self._access_exp - 60:
            return self._access_token
        body = urllib.parse.urlencode({
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
            "assertion": self._assertion(now),
        }).encode()
        status, resp = self._http("POST", self.sa.get("token_uri", "https://oauth2.googleapis.com/token"),
                                  {"Content-Type": "application/x-www-form-urlencoded"}, body)
        if status != 200:
            raise RuntimeError(f"FCM authentication failed ({status}): {resp[:200]!r}")
        data = json.loads(resp)
        self._access_token = data["access_token"]
        self._access_exp = now + int(data.get("expires_in", 3600))
        return self._access_token

    # -- sending -----------------------------------------------------------
    def _send_one(self, token: str, ev: AlertEvent, retry_auth: bool = True) -> str:
        """Returns 'ok', 'gone' (token expired, will be removed) or 'error'."""
        url = f"https://fcm.googleapis.com/v1/projects/{self.project_id}/messages:send"
        headers = {"Authorization": f"Bearer {self._get_access_token()}",
                   "Content-Type": "application/json; charset=utf-8"}
        status, resp = self._http("POST", url, headers, json.dumps(build_fcm_message(token, ev)).encode())
        if status == 200:
            return "ok"
        if status == 401 and retry_auth:
            self._get_access_token(force=True)
            return self._send_one(token, ev, retry_auth=False)
        detail = resp.decode("utf-8", "replace")
        if status == 404 or "UNREGISTERED" in detail or (status == 400 and "registration token" in detail):
            return "gone"
        log.error("FCM send failed (%s): %s", status, detail[:300])
        return "error"

    def send_sync(self, ev: AlertEvent) -> dict[str, int]:
        result = {"ok": 0, "gone": 0, "error": 0}
        gone: list[str] = []
        for token in self._tokens():
            r = self._send_one(token, ev)
            result[r] += 1
            if r == "gone":
                gone.append(token)
        if gone:
            self._remove(gone)
            log.info("Removed %d expired FCM tokens", len(gone))
        return result

    async def send(self, ev: AlertEvent) -> None:
        try:
            await asyncio.to_thread(self.send_sync, ev)
        except Exception as e:  # a failed notification must not break polling
            log.error("FCM send failed: %s", e)


def create_notifier(settings: Settings, db: Any = None) -> Notifier:
    notifiers: list[Notifier] = []
    if settings.ntfy_topic:
        notifiers.append(NtfyNotifier(settings.ntfy_url, settings.ntfy_topic, settings.ntfy_token))
    if settings.fcm_service_account_file:
        if db is None:
            raise RuntimeError("FCM needs the database for looking up tokens")
        # An invalid key must not take the service down: FCM is skipped and the error is logged
        try:
            notifiers.append(FcmNotifier.from_file(settings.fcm_service_account_file,
                                                   db.push_tokens, db.remove_push_tokens))
            log.info("FCM notifications enabled")
        except Exception as e:
            log.error("FCM disabled: %s (%s)", e, settings.fcm_service_account_file)
    if not notifiers:
        return NullNotifier()
    return notifiers[0] if len(notifiers) == 1 else CompositeNotifier(notifiers)
