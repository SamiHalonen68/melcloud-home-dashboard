"""Prints MELCloud Home's complete user context (all buildings, units, capabilities and settings)
as JSON, exactly as the API returns it -- including fields the pymelcloudhome models drop.

    set -a; source /etc/lampo/lampo.env; set +a
    python -m app.tools.dump_context            # personal data masked (safe to share)
    python -m app.tools.dump_context --no-mask  # everything, keep it private

Read-only: it logs in and makes one GET request; no settings are changed.
Masked: names, e-mail, phone, addresses (incl. MAC), location, serial numbers, tokens; IDs are
shortened to their last 4 characters.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import sys
from typing import Any

os.environ.setdefault("SECRET_KEY", "dump")
os.environ.setdefault("APP_PASSWORD_HASH", "dump")

# Matched against the words of a camelCase key ("macAddress" -> mac, address), not substrings,
# so e.g. "immersionHeaterCapacity" is not mistaken for "city".
SENSITIVE = {"email", "firstname", "lastname", "surname", "phone", "address", "latitude", "longitude",
             "postcode", "postalcode", "zip", "street", "city", "serial", "token", "password", "secret"}
ID_KEYS = ("id", "userid", "buildingid", "unitid", "systemid", "connectedinterfaceidentifier")
EMAIL_RE = re.compile(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}")


def _words(key: str) -> set[str]:
    return {w.lower() for w in re.findall(r"[A-Z]?[a-z0-9]+|[A-Z]+(?![a-z])", key)} | {key.lower()}


def mask(value: Any, key: str = "") -> Any:
    """Recursively masks personal data so the output can be shared."""
    k = key.lower()
    if isinstance(value, dict):
        # A free-text "name" (e.g. a building named after its street address) is masked;
        # the name of a {"name", "value"} setting entry is a technical key and is kept.
        return {kk: ("***" if kk == "name" and "value" not in value and isinstance(vv, str) else mask(vv, kk))
                for kk, vv in value.items()}
    if isinstance(value, list):
        return [mask(v, key) for v in value]
    if value is None or isinstance(value, bool):
        return value
    if _words(key) & SENSITIVE:
        return "***"
    if k in ID_KEYS and isinstance(value, str) and len(value) > 4:
        return "…" + value[-4:]
    if isinstance(value, str) and EMAIL_RE.search(value):
        return EMAIL_RE.sub("***", value)
    return value


async def main(no_mask: bool) -> None:
    from app.config import get_settings
    from app.melcloud import PyMelCloudHome

    client = PyMelCloudHome(get_settings())
    await client.start()
    try:
        # The library parses this response into models that drop unknown fields; ask for the raw JSON.
        raw = await client._client._api_client.make_request("get", "user/context")
    finally:
        await client.close()
    print(json.dumps(raw if no_mask else mask(raw), indent=2, ensure_ascii=False, default=str))


if __name__ == "__main__":
    asyncio.run(main("--no-mask" in sys.argv[1:]))
