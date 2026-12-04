"""Single-user authentication without external libraries.

- The password is stored as a PBKDF2-SHA256 hash in an environment variable
  (create it with `python -m app.tools.hash_password`).
- Login returns an HMAC-signed token. The same token works for the browser and the
  Android app (Authorization: Bearer <token>).
- Revoking tokens: change SECRET_KEY and all old tokens stop working.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from typing import Any, Optional

PBKDF2_ITERATIONS = 600_000


def hash_password(password: str, iterations: int = PBKDF2_ITERATIONS) -> str:
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iters, salt_hex, hash_hex = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), int(iters))
        return hmac.compare_digest(dk.hex(), hash_hex)
    except (ValueError, TypeError):
        return False


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def create_token(secret: str, ttl_s: int, client: str = "web", now: Optional[float] = None) -> str:
    now = now if now is not None else time.time()
    payload = {"sub": "owner", "client": client, "iat": int(now), "exp": int(now + ttl_s)}
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    sig = _b64(hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}"


def verify_token(token: str, secret: str, now: Optional[float] = None) -> Optional[dict[str, Any]]:
    try:
        body, sig = token.split(".")
        expected = _b64(hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, expected):
            return None
        payload = json.loads(_unb64(body))
        if payload.get("exp", 0) < (now if now is not None else time.time()):
            return None
        return payload
    except (ValueError, json.JSONDecodeError):
        return None


class LoginRateLimiter:
    """Prevents password guessing: at most `max_attempts` failures per `window_s`."""

    def __init__(self, max_attempts: int = 5, window_s: int = 900):
        self.max_attempts = max_attempts
        self.window_s = window_s
        self._fails: dict[str, list[float]] = {}

    def allowed(self, key: str, now: Optional[float] = None) -> bool:
        now = now if now is not None else time.time()
        fails = [t for t in self._fails.get(key, []) if now - t < self.window_s]
        self._fails[key] = fails
        return len(fails) < self.max_attempts

    def fail(self, key: str, now: Optional[float] = None) -> None:
        self._fails.setdefault(key, []).append(now if now is not None else time.time())

    def reset(self, key: str) -> None:
        self._fails.pop(key, None)
