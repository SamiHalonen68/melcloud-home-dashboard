"""First test: logs in to MELCloud Home and prints the raw data and the normalized state.

    set -a; source /etc/lampo/lampo.env; set +a
    python -m app.tools.dump_raw

Needs no database, only MELCLOUD_EMAIL and MELCLOUD_PASSWORD.
If the normalized state has empty fields, find the right key in the raw data
and add it to the KEYMAP table in app/core/normalize.py.
"""
import asyncio
import json
import os

os.environ.setdefault("SECRET_KEY", "dump")
os.environ.setdefault("APP_PASSWORD_HASH", "dump")

from app.config import get_settings  # noqa: E402
from app.core.normalize import normalize  # noqa: E402
from app.melcloud import create_client  # noqa: E402


async def main() -> None:
    client = create_client(get_settings())
    await client.start()
    try:
        raw = await client.raw()
        print("=== RAW DATA ===")
        print(json.dumps(raw, indent=2, ensure_ascii=False, default=str))
        print("\n=== NORMALIZED (ATW units) ===")
        for d in raw:
            if str(d.get("device_type", "")).lower() != "atwunit":
                continue
            snap = normalize(str(d["id"]), d.get("name") or "VILP", d["state"])
            print(json.dumps(snap.to_dict(), indent=2, ensure_ascii=False))
            empty = [k for k, v in snap.metrics().items() if v is None]
            if empty:
                print(f"\nNote: empty fields: {', '.join(empty)}")
    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())
