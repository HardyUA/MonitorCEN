from __future__ import annotations

from pathlib import Path
from typing import Optional

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import router as api_router
from app.config import Settings, settings as default_settings
from app.db import Database
from app.services.sync import SyncService

STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app(
    db_path: Optional[Path | str] = None, cfg: Optional[Settings] = None
) -> FastAPI:
    active_cfg = cfg or default_settings
    app = FastAPI(
        title="SuperMarket Tracker (Сільпо, АТБ, ЕКО-маркет)",
        version="1.0.0",
    )

    database = Database(db_path or active_cfg.db_path)
    app.state.cfg = active_cfg
    app.state.db = database
    app.state.sync_service = SyncService(database, active_cfg)

    app.include_router(api_router)
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC_DIR / "index.html")

    return app


app = create_app()
