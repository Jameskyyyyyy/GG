from __future__ import annotations

import logging
from pathlib import Path
import threading
import time

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from .config import settings
from .database import Base, db_session, engine
from .models import entities  # noqa: F401
from .routers.api import router as api_router
from .services.queue_worker import process_due_send_jobs


PROJECT_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_STATIC_DIR = PROJECT_ROOT / "frontend" / "static"
logger = logging.getLogger(__name__)


def _embedded_worker_loop(stop_event: threading.Event) -> None:
    while not stop_event.is_set():
        try:
            with db_session() as db:
                result = process_due_send_jobs(db, limit=50)
            if (result.get("sent") or 0) > 0:
                logger.info("Embedded sender processed jobs: %s", result)
        except Exception:  # noqa: BLE001
            logger.exception("Embedded sender loop failed")
        stop_event.wait(10.0)


def create_app() -> FastAPI:
    app = FastAPI(title=settings.app_name, version="0.1.0")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.on_event("startup")
    def _startup() -> None:
        Base.metadata.create_all(bind=engine)
        if getattr(app.state, "embedded_worker_started", False):
            return
        stop_event = threading.Event()
        thread = threading.Thread(target=_embedded_worker_loop, args=(stop_event,), name="embedded-send-worker", daemon=True)
        thread.start()
        app.state.embedded_worker_started = True
        app.state.embedded_worker_stop_event = stop_event
        app.state.embedded_worker_thread = thread
        logger.info("Embedded send worker started (10s polling)")

    @app.on_event("shutdown")
    def _shutdown() -> None:
        stop_event = getattr(app.state, "embedded_worker_stop_event", None)
        if stop_event is not None:
            stop_event.set()
        thread = getattr(app.state, "embedded_worker_thread", None)
        if thread is not None and thread.is_alive():
            thread.join(timeout=1.0)

    @app.get("/", response_model=None)
    def root() -> Response:
        index_path = FRONTEND_STATIC_DIR / "index.html"
        if index_path.exists():
            return FileResponse(index_path)
        return JSONResponse({"app": settings.app_name, "status": "ok"})

    if FRONTEND_STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(FRONTEND_STATIC_DIR)), name="static")

    app.include_router(api_router)
    return app


app = create_app()
