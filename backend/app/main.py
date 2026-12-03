"""Speakify FastAPI application entry point."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api import analytics_routes, auth_routes, intelligence_routes, sessions_routes, ws_routes
from app.config import detect_hardware, get_settings
from app.database.engine import close_db, init_db
from app.speech.transcriber import get_shared_whisper_engine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("speakify")


@asynccontextmanager
async def lifespan(app: FastAPI):  # noqa: ARG001
    settings = get_settings()
    settings.ensure_directories()
    await init_db()
    hw = detect_hardware()
    logger.info(
        "Speakify %s starting | %s (%s) | RAM=%.1fGB | recommended_backend=%s | model=%s",
        __version__,
        hw.cpu_brand,
        hw.architecture,
        hw.ram_total_gb,
        hw.recommended_backend,
        hw.recommended_model,
    )
    yield
    await close_db()
    logger.info("Speakify shutdown complete.")


app = FastAPI(
    title="Speakify API",
    description="Every Voice. Every Language. Understood. — Local-first multilingual speech intelligence platform.",
    version=__version__,
    lifespan=lifespan,
)

settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_routes.router)
app.include_router(sessions_routes.router)
app.include_router(intelligence_routes.router)
app.include_router(analytics_routes.router)
app.include_router(ws_routes.router)


@app.get("/api/health")
async def health_check() -> dict:
    hw = detect_hardware()
    engine = get_shared_whisper_engine()
    return {
        "status": "ok",
        "version": __version__,
        "asr_backend": engine.backend,
        "asr_model": engine.model_size,
        "asr_loaded": engine.is_loaded,
        "hardware": hw.cpu_brand,
    }
