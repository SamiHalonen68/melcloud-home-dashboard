"""REST API. The same API serves the Vue frontend and the Android/Wear OS apps."""
from __future__ import annotations

import asyncio
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, model_validator

from .core.alerts import RULE_TYPES, SEVERITIES
from .core.models import all_metric_labels, is_known_metric
from .core.security import LoginRateLimiter, create_token, verify_password, verify_token
from .service import CommandError, HeatService

router = APIRouter(prefix="/api")
_bearer = HTTPBearer(auto_error=False)
_limiter = LoginRateLimiter()


def svc(request: Request) -> HeatService:
    return request.app.state.service


def require_auth(request: Request,
                 cred: Optional[HTTPAuthorizationCredentials] = Depends(_bearer)) -> dict[str, Any]:
    s = request.app.state.settings
    payload = verify_token(cred.credentials, s.secret_key) if cred else None
    if payload is None:
        raise HTTPException(401, "Kirjautuminen vaaditaan", headers={"WWW-Authenticate": "Bearer"})
    return payload


# -- authentication --------------------------------------------------------
class LoginIn(BaseModel):
    password: str
    client: Literal["web", "android"] = "web"


@router.post("/auth/login")
async def login(body: LoginIn, request: Request) -> dict[str, Any]:
    s = request.app.state.settings
    ip = request.client.host if request.client else "?"
    if not _limiter.allowed(ip):
        raise HTTPException(429, "Liian monta yritystä, odota 15 min")
    ok = await asyncio.to_thread(verify_password, body.password, s.app_password_hash)
    if not ok:
        _limiter.fail(ip)
        raise HTTPException(401, "Väärä salasana")
    _limiter.reset(ip)
    ttl = s.token_ttl_days * 86400
    return {"token": create_token(s.secret_key, ttl, body.client), "expires_in": ttl}


@router.get("/health")
async def health(request: Request) -> dict[str, Any]:
    service = svc(request)
    return {"ok": service.last_error is None, "last_poll": service.last_poll}


# -- status and history ----------------------------------------------------
@router.get("/status", dependencies=[Depends(require_auth)])
async def status(request: Request) -> dict[str, Any]:
    service = svc(request)
    data = service.status()
    data["unacknowledged_alerts"] = await asyncio.to_thread(service.db.unacknowledged_count)
    return data


@router.get("/devices/{device_id}/history", dependencies=[Depends(require_auth)])
async def history(device_id: str, request: Request, hours: float = 24) -> list[dict[str, Any]]:
    hours = min(max(hours, 1), 24 * 365)
    return await asyncio.to_thread(svc(request).db.history, device_id, hours)


@router.get("/sensors", dependencies=[Depends(require_auth)])
async def sensors(request: Request) -> list[dict[str, Any]]:
    """External sensors (WeatherHub): latest readings per channel."""
    from datetime import datetime, timezone
    return svc(request).sensor_status(datetime.now(timezone.utc))


@router.get("/sensors/{sensor_id}/history", dependencies=[Depends(require_auth)])
async def sensor_history(sensor_id: str, request: Request, hours: float = 24) -> list[dict[str, Any]]:
    service = svc(request)
    if sensor_id.upper() not in {c.id for c in service.sensor_configs}:
        raise HTTPException(404, "Tuntematon anturi")
    hours = min(max(hours, 1), 24 * 365)
    return await asyncio.to_thread(service.db.sensor_history, sensor_id.upper(), hours)


@router.get("/energy/daily", dependencies=[Depends(require_auth)])
async def energy_daily(request: Request, days: int = 30) -> dict[str, Any]:
    """Daily electricity consumption (Oma Helen) ending yesterday. Missing days are omitted."""
    return await request.app.state.energy.daily(min(max(days, 1), 366))


@router.post("/energy/refresh", dependencies=[Depends(require_auth)])
async def energy_refresh(request: Request) -> dict[str, Any]:
    """Fetches consumption from Oma Helen immediately (the login takes a few seconds)."""
    energy = request.app.state.energy
    if not energy.enabled:
        raise HTTPException(409, "Helen-tunnuksia ei ole asetettu (HELEN_USERNAME, HELEN_PASSWORD)")
    ok = await energy.fetch_now()
    return {"ok": ok, "last_error": energy.last_error}


@router.get("/spot/prices", dependencies=[Depends(require_auth)])
async def spot_prices(request: Request, days: int = 2) -> dict[str, Any]:
    """Spot prices (c/kWh incl. VAT) from today on, grouped by Finnish calendar day."""
    return await request.app.state.spot.prices(min(max(days, 1), 7))


@router.post("/spot/refresh", dependencies=[Depends(require_auth)])
async def spot_refresh(request: Request) -> dict[str, Any]:
    spot = request.app.state.spot
    if not spot.enabled:
        raise HTTPException(409, "Pörssihintojen haku ei ole käytössä (SPOT_SOURCE)")
    ok = await spot.fetch_now()
    return {"ok": ok, "last_error": spot.last_error}


@router.get("/debug/raw", dependencies=[Depends(require_auth)])
async def raw(request: Request) -> Any:
    """Raw MELCloud data. Shows the actual key names for normalize.py."""
    return await svc(request).client.raw()


@router.post("/refresh", dependencies=[Depends(require_auth)])
async def refresh(request: Request) -> dict[str, Any]:
    """Fetches the state from MELCloud (and the sensors) right away, bypassing the cache, and
    waits for it to finish. Typically a few seconds; a MELCloud re-login takes 10–20 s."""
    service = svc(request)
    ok = await service.refresh_now()
    return {"ok": ok, "last_poll": service.last_poll, "last_error": service.last_error}


# -- control ---------------------------------------------------------------
class TempIn(BaseModel):
    temperature: float


class BoolIn(BaseModel):
    enabled: bool


async def _run(coro) -> dict[str, bool]:
    try:
        await coro
    except CommandError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@router.post("/devices/{device_id}/zones/{zone}/target")
async def set_zone(device_id: str, zone: int, body: TempIn, request: Request,
                   user: dict = Depends(require_auth)) -> dict[str, bool]:
    return await _run(svc(request).set_zone_target(device_id, zone, body.temperature, user["client"]))


@router.post("/devices/{device_id}/tank/target")
async def set_tank(device_id: str, body: TempIn, request: Request,
                   user: dict = Depends(require_auth)) -> dict[str, bool]:
    return await _run(svc(request).set_tank_target(device_id, body.temperature, user["client"]))


@router.post("/devices/{device_id}/forced-hot-water")
async def set_fhw(device_id: str, body: BoolIn, request: Request,
                  user: dict = Depends(require_auth)) -> dict[str, bool]:
    return await _run(svc(request).set_forced_hot_water(device_id, body.enabled, user["client"]))


@router.post("/devices/{device_id}/power")
async def set_power(device_id: str, body: BoolIn, request: Request,
                    user: dict = Depends(require_auth)) -> dict[str, bool]:
    return await _run(svc(request).set_power(device_id, body.enabled, user["client"]))


# -- alerts ----------------------------------------------------------------
@router.get("/alerts", dependencies=[Depends(require_auth)])
async def alerts(request: Request, active: bool = False, limit: int = 100) -> list[dict[str, Any]]:
    rows = await asyncio.to_thread(svc(request).db.alerts, active, min(limit, 1000))
    return [r.to_dict() for r in rows]


class AckIn(BaseModel):
    ids: Optional[list[int]] = None      # None = acknowledge all


@router.post("/alerts/ack", dependencies=[Depends(require_auth)])
async def ack(body: AckIn, request: Request) -> dict[str, int]:
    return {"acknowledged": await asyncio.to_thread(svc(request).db.acknowledge, body.ids)}


# -- push notifications (Android / FCM) -----------------------------------
class PushRegisterIn(BaseModel):
    token: str = Field(min_length=20, max_length=512)
    platform: Literal["android"] = "android"
    name: Optional[str] = Field(None, max_length=120)     # e.g. the phone model


class PushTokenIn(BaseModel):
    token: str = Field(min_length=20, max_length=512)


@router.post("/push/register", dependencies=[Depends(require_auth)])
async def push_register(body: PushRegisterIn, request: Request) -> dict[str, Any]:
    """Called by the app after login and whenever FCM issues a new token."""
    row = await asyncio.to_thread(svc(request).db.register_push_device, body.token, body.platform, body.name)
    return {"ok": True, "device": row.to_dict(), "fcm_enabled": bool(request.app.state.settings.fcm_service_account_file)}


@router.post("/push/unregister", dependencies=[Depends(require_auth)])
async def push_unregister(body: PushTokenIn, request: Request) -> dict[str, bool]:
    """Called by the app on logout."""
    return {"ok": await asyncio.to_thread(svc(request).db.unregister_push_device, body.token)}


@router.get("/push/devices", dependencies=[Depends(require_auth)])
async def push_devices(request: Request) -> list[dict[str, Any]]:
    return [r.to_dict() for r in await asyncio.to_thread(svc(request).db.push_devices)]


@router.post("/push/test", dependencies=[Depends(require_auth)])
async def push_test(request: Request) -> dict[str, Any]:
    """Sends a test notification to all registered devices via FCM."""
    from datetime import datetime, timezone

    from .core.alerts import AlertEvent
    from .notify import CompositeNotifier, FcmNotifier

    n = svc(request).notifier
    fcm = [x for x in (n.notifiers if isinstance(n, CompositeNotifier) else [n]) if isinstance(x, FcmNotifier)]
    if not fcm:
        raise HTTPException(409, "FCM ei ole käytössä (FCM_SERVICE_ACCOUNT_FILE puuttuu)")
    ev = AlertEvent(rule_id=0, rule_name="Lampo: testi-ilmoitus", device_id="test", kind="triggered",
                    severity="info", message="Ilmoitukset toimivat 👍", value=None,
                    ts=datetime.now(timezone.utc))
    try:
        result = await asyncio.to_thread(fcm[0].send_sync, ev)
    except Exception as e:
        raise HTTPException(502, f"FCM-lähetys epäonnistui: {e}")
    return {"ok": result["ok"] > 0, "sent": result["ok"], "gone": result["gone"], "error": result["error"]}


# -- alert rules -----------------------------------------------------------
class RuleIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    type: Literal[RULE_TYPES]  # type: ignore[valid-type]
    metric: Optional[str] = None
    threshold: Optional[float] = None
    hysteresis: float = Field(0.5, ge=0, le=20)
    min_duration_s: int = Field(0, ge=0, le=86400)
    external_only: bool = True
    cooldown_s: int = Field(0, ge=0, le=86400)
    severity: Literal[SEVERITIES] = "warning"  # type: ignore[valid-type]
    enabled: bool = True
    device_id: Optional[str] = None

    @model_validator(mode="after")
    def check(self) -> "RuleIn":
        if self.type in ("below", "above", "change") and not is_known_metric(self.metric):
            raise ValueError("Tuntematon tai puuttuva metric")
        if self.type in ("below", "above", "offline") and self.threshold is None:
            raise ValueError("threshold vaaditaan tälle sääntötyypille")
        return self


@router.get("/rules/meta", dependencies=[Depends(require_auth)])
async def rules_meta() -> dict[str, Any]:
    return {"types": RULE_TYPES, "severities": SEVERITIES, "metrics": all_metric_labels()}


@router.get("/rules", dependencies=[Depends(require_auth)])
async def list_rules(request: Request) -> list[dict[str, Any]]:
    return [r.to_dict() for r in await asyncio.to_thread(svc(request).db.rules)]


@router.post("/rules", dependencies=[Depends(require_auth)])
async def create_rule(body: RuleIn, request: Request) -> dict[str, Any]:
    service = svc(request)
    row = await asyncio.to_thread(service.db.create_rule, body.model_dump())
    await service.reload_rules()
    return row.to_dict()


@router.put("/rules/{rule_id}", dependencies=[Depends(require_auth)])
async def update_rule(rule_id: int, body: RuleIn, request: Request) -> dict[str, Any]:
    service = svc(request)
    row = await asyncio.to_thread(service.db.update_rule, rule_id, body.model_dump())
    if row is None:
        raise HTTPException(404)
    # the rule changed: close its open alerts and reset its state
    await asyncio.to_thread(service.db.resolve_rule_alerts, rule_id)
    service.engine.forget_rule(rule_id)
    await service.reload_rules()
    return row.to_dict()


@router.delete("/rules/{rule_id}", dependencies=[Depends(require_auth)])
async def delete_rule(rule_id: int, request: Request) -> dict[str, bool]:
    service = svc(request)
    await asyncio.to_thread(service.db.resolve_rule_alerts, rule_id)
    if not await asyncio.to_thread(service.db.delete_rule, rule_id):
        raise HTTPException(404)
    service.engine.forget_rule(rule_id)
    await service.reload_rules()
    return {"ok": True}
