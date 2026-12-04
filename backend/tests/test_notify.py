"""FCM sender without network: a fake HTTP layer and a self-generated RSA key."""
import asyncio
import base64
import json
import urllib.parse
from datetime import datetime, timezone

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from app.core.alerts import AlertEvent
from app.notify import CompositeNotifier, FcmNotifier, build_fcm_message

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
SA = {
    "type": "service_account",
    "project_id": "lampo-test",
    "client_email": "fcm@lampo-test.iam.gserviceaccount.com",
    "private_key_id": "kid1",
    "private_key": KEY.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                     serialization.NoEncryption()).decode(),
    "token_uri": "https://oauth2.googleapis.com/token",
}
T0 = datetime(2026, 11, 25, 12, 0, tzinfo=timezone.utc)


def ev(kind="triggered", severity="critical"):
    return AlertEvent(rule_id=5, rule_name="Laitevirhe", device_id="dev1", kind=kind,
                      severity=severity, message="Pannuhuone: virhe E4", value="E4", ts=T0)


class FakeHttp:
    def __init__(self, send_responses):
        self.calls = []
        self.send_responses = list(send_responses)   # (status, body) per messages:send
        self.token_requests = 0

    def __call__(self, method, url, headers, body):
        self.calls.append((method, url, headers, body))
        if url.endswith("/token"):
            self.token_requests += 1
            return 200, json.dumps({"access_token": f"at{self.token_requests}", "expires_in": 3600}).encode()
        return self.send_responses.pop(0)


def make(tokens, responses):
    store = {"tokens": list(tokens), "removed": []}
    http = FakeHttp(responses)
    n = FcmNotifier(SA, lambda: list(store["tokens"]),
                    lambda gone: store["removed"].extend(gone), http=http)
    return n, http, store


def _b64d(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def test_message_channels_and_priority():
    m = build_fcm_message("tok", ev())["message"]
    assert m["token"] == "tok"
    assert m["notification"]["title"] == "Laitevirhe"
    assert m["android"]["priority"] == "HIGH"
    assert m["android"]["notification"]["channel_id"] == "alerts_critical"
    assert m["data"]["rule_id"] == "5" and all(isinstance(v, str) for v in m["data"].values())

    r = build_fcm_message("tok", ev(kind="resolved"))["message"]
    assert r["notification"]["title"].startswith("✅")
    assert r["android"]["priority"] == "NORMAL"
    assert r["android"]["notification"]["channel_id"] == "alerts_resolved"
    # same tag -> the resolved notification replaces the triggered one on the phone
    assert r["android"]["notification"]["tag"] == m["android"]["notification"]["tag"]


def test_jwt_assertion_is_signed_with_service_account_key():
    n, http, _ = make(["t1"], [(200, b"{}")])
    n.send_sync(ev())
    method, url, headers, body = http.calls[0]
    assert url == SA["token_uri"]
    assertion = urllib.parse.parse_qs(body.decode())["assertion"][0]
    h, c, s = assertion.split(".")
    claims = json.loads(_b64d(c))
    assert claims["iss"] == SA["client_email"]
    assert claims["scope"].endswith("firebase.messaging")
    KEY.public_key().verify(_b64d(s), f"{h}.{c}".encode(), padding.PKCS1v15(), hashes.SHA256())


def test_send_to_all_tokens_and_reuse_access_token():
    n, http, store = make(["t1", "t2"], [(200, b"{}"), (200, b"{}")])
    assert n.send_sync(ev()) == {"ok": 2, "gone": 0, "error": 0}
    sends = [c for c in http.calls if "messages:send" in c[1]]
    assert len(sends) == 2 and http.token_requests == 1
    assert "/projects/lampo-test/" in sends[0][1]
    assert sends[0][2]["Authorization"] == "Bearer at1"
    assert json.loads(sends[1][3])["message"]["token"] == "t2"


def test_unregistered_token_is_removed():
    gone = json.dumps({"error": {"status": "NOT_FOUND", "details": [{"errorCode": "UNREGISTERED"}]}}).encode()
    n, http, store = make(["old", "good"], [(404, gone), (200, b"{}")])
    assert n.send_sync(ev()) == {"ok": 1, "gone": 1, "error": 0}
    assert store["removed"] == ["old"]


def test_expired_access_token_is_refreshed_once():
    n, http, store = make(["t1"], [(401, b"expired"), (200, b"{}")])
    assert n.send_sync(ev())["ok"] == 1
    assert http.token_requests == 2


def test_server_error_keeps_token():
    n, http, store = make(["t1"], [(500, b"oops")])
    assert n.send_sync(ev()) == {"ok": 0, "gone": 0, "error": 1}
    assert store["removed"] == []


def test_wrong_key_file_does_not_crash_service(tmp_path, caplog):
    from app.config import Settings
    from app.notify import NullNotifier, create_notifier

    f = tmp_path / "key.json"
    f.write_text(json.dumps({"project_info": {"project_id": "x"}, "client": []}))   # google-services.json
    s = Settings(secret_key="x", app_password_hash="x", ntfy_topic="", fcm_service_account_file=str(f))

    class Db:
        def push_tokens(self): return []
        def remove_push_tokens(self, t): pass

    n = create_notifier(s, Db())
    assert isinstance(n, NullNotifier)
    assert "google-services.json" in caplog.text


def test_composite_isolates_failures():
    sent = []

    class Boom:
        async def send(self, e):
            raise RuntimeError("kanava rikki")

    class Ok:
        async def send(self, e):
            sent.append(e)

    asyncio.run(CompositeNotifier([Boom(), Ok()]).send(ev()))
    assert len(sent) == 1
