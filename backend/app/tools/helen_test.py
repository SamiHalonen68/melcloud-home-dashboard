"""Helen connection test: logs in to Oma Helen and prints daily consumption for the last 30 days.

Standalone: needs only the oma-helen-cli package (no database or other settings).

    pip install "oma-helen-cli==1.8.0"
    python -m app.tools.helen_test

Credentials are read from HELEN_USERNAME and HELEN_PASSWORD; if missing, the script asks
for them (the password is not echoed). Finally the first day is printed raw to show the
field format (timestamps, units).
"""
from __future__ import annotations

import getpass
import json
import os
from dataclasses import asdict, is_dataclass
from datetime import date, timedelta

from helenservice.api_client import HelenApiClient

DAYS = 30


def _as_dict(obj) -> dict:
    if is_dataclass(obj):
        return asdict(obj)
    return dict(getattr(obj, "__dict__", {}))


def main() -> None:
    username = os.environ.get("HELEN_USERNAME") or input("Oma Helen username: ").strip()
    password = os.environ.get("HELEN_PASSWORD") or getpass.getpass("Oma Helen password: ")

    client = HelenApiClient().login_and_init(username, password)
    try:
        print("Login OK")
        print("Delivery sites:", client.get_all_delivery_site_ids())

        # Meter data arrives with about a one-day delay, so the range ends yesterday
        end = date.today() - timedelta(days=1)
        start = end - timedelta(days=DAYS - 1)
        resp = client.get_daily_measurements_between_dates(start, end)

        print(f"\nRange {start} - {end}, resolution {resp.resolution}, units {resp.units}")
        total = 0.0
        for s in resp.series:
            kwh = s.electricity
            if kwh is not None:
                total += abs(kwh)
            print(f"{s.start}  {kwh if kwh is not None else '-':>8}  "
                  f"outdoor {s.ambient_temperature if s.ambient_temperature is not None else '-'}")
        print(f"\nDays {len(resp.series)}, total {total:.2f}")
        if resp.missing_series:
            print("Missing series:", resp.missing_series)

        if resp.series:
            print("\n=== FIRST DAY, RAW ===")
            print(json.dumps(_as_dict(resp.series[0]), indent=2, ensure_ascii=False, default=str))
    finally:
        client.close()


if __name__ == "__main__":
    main()
