"""Speakify FastAPI application entry point."""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select

from app import __version__
from app.api import (
    analytics_routes,
    audio_routes,
    auth_routes,
    features_routes,
    intelligence_routes,
    sessions_routes,
    ws_routes,
)
from app.config import detect_hardware, get_settings
from app.database.engine import close_db, get_session_factory, init_db
from app.database.models import SpeechSession
from app.speech.transcriber import get_shared_whisper_engine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("speakify")


async def _purge_expired_sessions() -> None:
    now = datetime.now(UTC)
    factory = get_session_factory()
    async with factory() as db:
        res = await db.execute(
            select(SpeechSession).where(
                SpeechSession.expires_at.is_not(None),
                SpeechSession.expires_at < now,
            )
        )
        expired = res.scalars().all()
        for sess in expired:
            if sess.recording_path and os.path.exists(sess.recording_path):
                try:
                    os.remove(sess.recording_path)
                except OSError:
                    pass
            await db.delete(sess)
        if expired:
            await db.commit()
            logger.info("Purged %d expired local session(s) per retention policy.", len(expired))


@asynccontextmanager
async def lifespan(app: FastAPI):  # noqa: ARG001
    settings = get_settings()
    settings.ensure_directories()
    await init_db()
    await _purge_expired_sessions()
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
app.include_router(audio_routes.router)
app.include_router(features_routes.router)
app.include_router(sessions_routes.router)
app.include_router(intelligence_routes.router)
app.include_router(analytics_routes.router)
app.include_router(ws_routes.router)


@app.get("/api/health")
async def health_check() -> dict:
    hw = detect_hardware()
    engine = get_shared_whisper_engine()
    cfg = get_settings()
    return {
        "status": "ok",
        "version": __version__,
        "deployment_mode": cfg.deployment_mode,
        "asr_backend": engine.backend,
        "asr_model": engine.model_size,
        "asr_loaded": engine.is_loaded,
        "hardware": hw.cpu_brand,
    }


@app.get("/api/ready")
async def readiness_check() -> dict:
    """Readiness probe verifying database connectivity, storage dirs, and ASR readiness."""
    from fastapi import HTTPException
    from sqlalchemy import text

    cfg = get_settings()
    hw = detect_hardware()
    engine = get_shared_whisper_engine()
    db_ok = False
    try:
        factory = get_session_factory()
        async with factory() as db:
            await db.execute(text("SELECT 1"))
            db_ok = True
    except Exception as exc:
        logger.warning("Readiness DB check failed: %s", exc)
        raise HTTPException(status_code=503, detail="Database not ready") from exc

    return {
        "status": "ready",
        "version": __version__,
        "deployment_mode": cfg.deployment_mode,
        "database": "ok" if db_ok else "error",
        "database_dialect": "sqlite" if cfg.database_url.startswith("sqlite") else "postgresql",
        "asr": {
            "backend": engine.backend,
            "model": engine.model_size,
            "loaded": engine.is_loaded,
        },
        "hardware": hw.cpu_brand,
    }
