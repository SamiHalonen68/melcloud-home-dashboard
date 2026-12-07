"""Day-ahead electricity spot prices for Finland.

Sources:
- ENTSO-E Transparency Platform (official, needs a free API token: ENTSOE_TOKEN).
  https://web-api.tp.entsoe.eu/api, documentType A44, bidding zone 10YFI-1--------U.
- Elering (Estonian TSO) public dashboard API, no key. Used when no ENTSO-E token is set
  (SPOT_SOURCE=auto) or when chosen explicitly (SPOT_SOURCE=elering).

The other source is a fallback: if the preferred one fails, the same fetch is made from the
other (ENTSO-E is only available with a token).

Both give the market price in €/MWh without VAT. Since October 2025 the day-ahead market uses
15-minute periods; the resolution of every price is stored, so hourly data works too.
Prices for the next day are published at about 13:00 Finnish time (usually ~13:45 in the APIs).

Prices are fetched in the background for yesterday, today and tomorrow and stored in the
spot_prices table. The API converts them to c/kWh including VAT (SPOT_VAT_PCT); VAT is not
added to negative prices.
"""
from __future__ import annotations

import asyncio
import json
import logging
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import TYPE_CHECKING, Any, Callable, Optional
from zoneinfo import ZoneInfo

if TYPE_CHECKING:
    from .config import Settings
    from .db import Database

log = logging.getLogger("lampo.spot")

HELSINKI = ZoneInfo("Europe/Helsinki")
ENTSOE_URL = "https://web-api.tp.entsoe.eu/api"
ENTSOE_AREA_FI = "10YFI-1--------U"
ELERING_URL = "https://dashboard.elering.ee/api/nps/price"


class SpotError(Exception):
    pass


@dataclass
class SpotPrice:
    ts: datetime          # start of the period, aware UTC
    minutes: int          # length of the period (15 or 60)
    eur_mwh: float        # market price without VAT

    @property
    def end(self) -> datetime:
        return self.ts + timedelta(minutes=self.minutes)


def local_midnight(d: date) -> datetime:
    """Start of the given Finnish calendar day as aware UTC."""
    return datetime.combine(d, time(), HELSINKI).astimezone(timezone.utc)


def consumer_price(eur_mwh: float, vat_pct: float) -> float:
    """€/MWh without VAT -> c/kWh with VAT (no VAT on negative prices)."""
    c = eur_mwh / 10
    return round(c * (1 + vat_pct / 100) if c > 0 else c, 3)


# -- ENTSO-E ----------------------------------------------------------------
def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child(el: ET.Element, name: str) -> Optional[ET.Element]:
    return next((c for c in el if _local(c.tag) == name), None)


def _text(el: Optional[ET.Element], *path: str) -> Optional[str]:
    for name in path:
        if el is None:
            return None
        el = _child(el, name)
    return el.text.strip() if el is not None and el.text else None


def _parse_ts(s: str) -> datetime:
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def _resolution_minutes(s: str) -> int:
    # ISO 8601 durations used by ENTSO-E: PT15M, PT30M, PT60M
    if s.startswith("PT") and s.endswith("M") and s[2:-1].isdigit():
        return int(s[2:-1])
    if s == "PT1H":
        return 60
    raise SpotError(f"Unsupported ENTSO-E resolution {s!r}")


def parse_entsoe(xml_text: str | bytes) -> list[SpotPrice]:
    """Parses a Publication_MarketDocument (A44). An acknowledgement saying there is no data
    (e.g. tomorrow is not published yet) gives an empty list; other acknowledgements raise."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as e:
        raise SpotError(f"ENTSO-E returned invalid XML: {e}") from e

    if _local(root.tag) == "Acknowledgement_MarketDocument":
        reason = _text(root, "Reason", "text") or ""
        code = _text(root, "Reason", "code") or ""
        if code == "999" or "no matching data" in reason.lower():
            return []
        raise SpotError(f"ENTSO-E: {reason or code or 'unknown error'}")

    out: dict[datetime, SpotPrice] = {}
    for period in root.iter():
        if _local(period.tag) != "Period":
            continue
        start_s = _text(period, "timeInterval", "start")
        end_s = _text(period, "timeInterval", "end")
        res_s = _text(period, "resolution")
        if not (start_s and end_s and res_s):
            continue
        start, end = _parse_ts(start_s), _parse_ts(end_s)
        minutes = _resolution_minutes(res_s)
        points: dict[int, float] = {}
        for p in period:
            if _local(p.tag) == "Point":
                pos, amount = _text(p, "position"), _text(p, "price.amount")
                if pos and amount:
                    points[int(pos)] = float(amount)
        # Curve type A03: a position is left out when the price equals the previous one
        n = int((end - start) / timedelta(minutes=minutes))
        last: Optional[float] = None
        for pos in range(1, n + 1):
            last = points.get(pos, last)
            if last is None:
                continue
            ts = start + timedelta(minutes=minutes * (pos - 1))
            out.setdefault(ts, SpotPrice(ts, minutes, last))
    return sorted(out.values(), key=lambda p: p.ts)


# -- Elering ----------------------------------------------------------------
def parse_elering(data: dict[str, Any], area: str = "fi") -> list[SpotPrice]:
    """{"success": true, "data": {"fi": [{"timestamp": unix_s, "price": €/MWh}, ...]}}"""
    if not data.get("success", True):
        raise SpotError(f"Elering: {data.get('messages') or 'request failed'}")
    rows = sorted((int(r["timestamp"]), float(r["price"]))
                  for r in (data.get("data") or {}).get(area, []) if r.get("price") is not None)
    if not rows:
        return []
    gaps = [b[0] - a[0] for a, b in zip(rows, rows[1:]) if b[0] > a[0]]
    minutes = min(gaps) // 60 if gaps else 60
    return [SpotPrice(datetime.fromtimestamp(t, timezone.utc), minutes, p) for t, p in rows]


# -- HTTP clients -----------------------------------------------------------
def _http_get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "lampo/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read()


class EntsoeClient:
    name = "entsoe"

    def __init__(self, token: str, get: Callable[[str], bytes] = _http_get):
        self.token = token
        self._get = get

    def _fetch_sync(self, start: datetime, end: datetime) -> list[SpotPrice]:
        fmt = lambda d: d.astimezone(timezone.utc).strftime("%Y%m%d%H%M")  # noqa: E731
        url = ENTSOE_URL + "?" + urllib.parse.urlencode({
            "securityToken": self.token, "documentType": "A44",
            "in_Domain": ENTSOE_AREA_FI, "out_Domain": ENTSOE_AREA_FI,
            "periodStart": fmt(start), "periodEnd": fmt(end)})
        try:
            body = self._get(url)
        except urllib.error.HTTPError as e:
            # Errors come as an acknowledgement document; "no data" also arrives as HTTP 400.
            # Never include the URL in the message: it contains the token.
            detail = e.read()
            try:
                return parse_entsoe(detail)
            except SpotError as pe:
                raise SpotError(f"ENTSO-E HTTP {e.code}: {pe}") from None
        return parse_entsoe(body)

    async def fetch(self, start: datetime, end: datetime) -> list[SpotPrice]:
        return await asyncio.to_thread(self._fetch_sync, start, end)


class EleringClient:
    name = "elering"

    def __init__(self, get: Callable[[str], bytes] = _http_get):
        self._get = get

    def _fetch_sync(self, start: datetime, end: datetime) -> list[SpotPrice]:
        fmt = lambda d: d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")  # noqa: E731
        url = ELERING_URL + "?" + urllib.parse.urlencode(
            {"start": fmt(start), "end": fmt(end - timedelta(seconds=1))})
        try:
            data = json.loads(self._get(url))
        except urllib.error.HTTPError as e:
            raise SpotError(f"Elering HTTP {e.code}") from None
        return parse_elering(data)

    async def fetch(self, start: datetime, end: datetime) -> list[SpotPrice]:
        return await asyncio.to_thread(self._fetch_sync, start, end)


def _describe(e: Exception) -> str:
    return str(e) if isinstance(e, SpotError) else f"{type(e).__name__}: {e}"


class FallbackClient:
    """Tries the sources in order; the first one that answers wins. A source that answers with
    no data (e.g. tomorrow not published yet) is a valid answer, not a failure.
    name = the source of the latest successful fetch; fallback_reason = why the preferred
    source was skipped in that fetch (None when it answered)."""

    def __init__(self, clients: list[Any]):
        self.clients = clients
        self.name = clients[0].name
        self.fallback_reason: Optional[str] = None

    async def fetch(self, start: datetime, end: datetime) -> list[SpotPrice]:
        errors = []
        for c in self.clients:
            try:
                prices = await c.fetch(start, end)
            except Exception as e:
                errors.append(_describe(e))
                if c is not self.clients[-1]:
                    log.warning("Spot prices from %s failed (%s), trying the next source", c.name, errors[-1])
                continue
            self.name = c.name
            self.fallback_reason = errors[0] if errors else None
            return prices
        raise SpotError(" / ".join(errors))


def create_spot_client(settings: "Settings") -> Optional[FallbackClient]:
    """The chosen source first, the other one as a fallback (ENTSO-E only with a token)."""
    source = (settings.spot_source or "auto").strip().lower()
    if source == "off":
        return None
    if source not in ("auto", "entsoe", "elering"):
        log.warning("Unknown SPOT_SOURCE %r; spot prices disabled", settings.spot_source)
        return None
    if source == "entsoe" and not settings.entsoe_token:
        log.warning("SPOT_SOURCE=entsoe but ENTSOE_TOKEN is missing; using Elering only")
    entsoe = [EntsoeClient(settings.entsoe_token)] if settings.entsoe_token else []
    elering = [EleringClient()]
    return FallbackClient(elering + entsoe if source == "elering" else entsoe + elering)


# -- service ----------------------------------------------------------------
class SpotService:
    def __init__(self, settings: "Settings", db: "Database", client: Any = "default",
                 now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self.s = settings
        self.db = db
        self.client = create_spot_client(settings) if client == "default" else client
        self._now = now
        self.last_fetch: Optional[datetime] = None
        self.last_error: Optional[str] = None
        self.tomorrow_complete = False
        self._task: Optional[asyncio.Task] = None
        self._lock = asyncio.Lock()

    @property
    def enabled(self) -> bool:
        return self.client is not None

    @property
    def source(self) -> Optional[str]:
        return getattr(self.client, "name", None)

    async def start(self) -> None:
        if self.enabled:
            log.info("Spot prices from %s", self.source)
            self._task = asyncio.create_task(self._loop(), name="lampo-spot")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def _loop(self) -> None:
        while True:
            ok = await self.fetch_now()
            await asyncio.sleep(self.next_delay(ok))

    def next_delay(self, ok: bool) -> float:
        """Seconds to the next fetch. Tomorrow's prices appear in the afternoon: poll every
        15 min from 13:15 until they are in, otherwise check once a day (at most 6 h apart)."""
        if not ok:
            return 1800
        local = self._now().astimezone(HELSINKI)
        release = local.replace(hour=13, minute=15, second=0, microsecond=0)
        if not self.tomorrow_complete and local >= release:
            return 900
        if release <= local:
            release += timedelta(days=1)
        return min((release - local).total_seconds(), 6 * 3600)

    def _today(self) -> date:
        return self._now().astimezone(HELSINKI).date()

    async def fetch_now(self) -> bool:
        if not self.client:
            return False
        async with self._lock:
            today = self._today()
            start, end = local_midnight(today - timedelta(days=1)), local_midnight(today + timedelta(days=2))
            try:
                prices = await self.client.fetch(start, end)
            except Exception as e:
                self.last_error = _describe(e)
                log.warning("Spot price fetch failed: %s", self.last_error)
                return False
            prices = [p for p in prices if start <= p.ts < end]
            await asyncio.to_thread(self.db.save_spot_prices, prices, self.source)
            t0, t1 = local_midnight(today + timedelta(days=1)), local_midnight(today + timedelta(days=2))
            covered = sum(p.minutes for p in prices if t0 <= p.ts < t1)
            self.tomorrow_complete = covered * 60 >= (t1 - t0).total_seconds()
            self.last_fetch = datetime.now(timezone.utc)
            self.last_error = None
            log.info("Spot prices: stored %d periods from %s (tomorrow %s)", len(prices), self.source,
                     "complete" if self.tomorrow_complete else "not yet published")
            return True

    async def prices(self, days: int) -> dict[str, Any]:
        """Prices from today on, grouped by Finnish calendar day, in c/kWh with VAT."""
        today = self._today()
        start, end = local_midnight(today), local_midnight(today + timedelta(days=days))
        rows: list[SpotPrice] = await asyncio.to_thread(self.db.spot_prices, start, end)
        vat = self.s.spot_vat_pct
        now = self._now()

        out_days = []
        for i in range(days):
            d = today + timedelta(days=i)
            d0, d1 = local_midnight(d), local_midnight(d + timedelta(days=1))
            day_rows = [r for r in rows if d0 <= r.ts < d1]
            if not day_rows:
                continue
            items = [{"ts": r.ts.isoformat(), "minutes": r.minutes,
                      "price": consumer_price(r.eur_mwh, vat)} for r in day_rows]
            total_min = sum(r.minutes for r in day_rows)
            avg = sum(it["price"] * it["minutes"] for it in items) / total_min
            out_days.append({
                "date": d.isoformat(),
                "complete": total_min * 60 >= (d1 - d0).total_seconds(),
                "avg": round(avg, 3),
                "min": min(items, key=lambda it: it["price"]),
                "max": max(items, key=lambda it: it["price"]),
                "prices": items,
            })

        current = next(({"ts": r.ts.isoformat(), "minutes": r.minutes,
                         "price": consumer_price(r.eur_mwh, vat)}
                        for r in rows if r.ts <= now < r.end), None)
        return {
            "enabled": self.enabled,
            "source": self.source,
            "unit": "c/kWh",
            "vat_pct": vat,
            "days": out_days,
            "current": current,
            "fallback_reason": getattr(self.client, "fallback_reason", None),
            "last_fetch": self.last_fetch.isoformat() if self.last_fetch else None,
            "last_error": self.last_error,
        }
