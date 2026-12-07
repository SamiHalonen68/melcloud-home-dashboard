"""Start: uvicorn app.main:app --host 127.0.0.1 --port 8000 --ws none"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .api import router
from .config import get_settings
from .db import Database
from .energy import EnergyService
from .melcloud import create_client
from .notify import create_notifier
from .service import HeatService
from .spot import SpotService

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    db = Database(settings.database_url)
    service = HeatService(settings, db, create_client(settings), create_notifier(settings, db))
    energy = EnergyService(settings, db)
    spot = SpotService(settings, db)
    app.state.settings = settings
    app.state.service = service
    app.state.energy = energy
    app.state.spot = spot
    await service.start()      # also creates the tables, so energy fetching starts only after this
    await energy.start()
    await spot.start()
    _mount_frontend(app, settings.frontend_dist)
    yield
    await spot.stop()
    await energy.stop()
    await service.stop()


app = FastAPI(title="Lampo – VILP-ohjaus", lifespan=lifespan,
              docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)
app.include_router(router)


def _mount_frontend(app: FastAPI, dist) -> None:
    """Serves the built Vue app. Unknown paths -> index.html (Vue Router)."""
    index = dist / "index.html"
    if not index.exists():
        logging.getLogger("lampo").warning("Frontend not found (%s) – serving the API only", dist)
        return
    if (dist / "assets").exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404)
        f = (dist / path).resolve()
        if path and f.is_file() and dist.resolve() in f.parents:
            return FileResponse(f)
        return FileResponse(index)
