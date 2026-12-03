"""Async SQLAlchemy engine and session management (SQLite + PostgreSQL compatible)."""

from __future__ import annotations

from collections.abc import AsyncGenerator

from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.config import get_settings


class Base(DeclarativeBase):
    """Declarative base for all Speakify ORM models."""


_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        settings = get_settings()
        is_sqlite = settings.database_url.startswith("sqlite")
        connect_args = {"check_same_thread": False, "timeout": 30} if is_sqlite else {}
        _engine = create_async_engine(
            settings.database_url,
            echo=False,
            future=True,
            pool_pre_ping=True,
            connect_args=connect_args,
        )
        if is_sqlite:
            @event.listens_for(_engine.sync_engine, "connect")
            def _set_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
                cursor = dbapi_connection.cursor()
                cursor.execute("PRAGMA journal_mode=WAL;")
                cursor.execute("PRAGMA synchronous=NORMAL;")
                cursor.execute("PRAGMA busy_timeout=30000;")
                cursor.execute("PRAGMA foreign_keys=ON;")
                cursor.close()
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )
    return _session_factory


async def init_db() -> None:
    """Create database tables and safely apply backward-compatible column additions."""
    from sqlalchemy import text

    from app.database import models  # noqa: F401

    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

        # Idempotent column upgrades for existing local SQLite databases
        if get_settings().database_url.startswith("sqlite"):
            migrations = [
                ("speech_sessions", "session_purpose", "VARCHAR(120) DEFAULT 'general'"),
                ("speech_sessions", "template_id", "VARCHAR(48)"),
                ("speech_sessions", "language_constraint_mode", "VARCHAR(24) DEFAULT 'single'"),
                ("speech_sessions", "expected_languages_json", "JSON DEFAULT '[\"en\"]'"),
                ("speech_sessions", "primary_language", "VARCHAR(16) DEFAULT 'en'"),
                ("speech_sessions", "expected_speaker_count", "INTEGER"),
                ("speech_sessions", "workspace_notes", "TEXT DEFAULT ''"),
                ("speech_sessions", "agenda_json", "JSON DEFAULT '[]'"),
                ("transcript_segments", "unexpected_script", "BOOLEAN DEFAULT 0"),
                ("transcript_segments", "unexpected_scripts_json", "JSON DEFAULT '[]'"),
                ("transcript_segments", "preprocessing_ms", "FLOAT DEFAULT 0.0"),
                ("transcript_segments", "e2e_latency_ms", "FLOAT DEFAULT 0.0"),
            ]
            for table, col, ddl in migrations:
                rows = (await conn.execute(text(f"PRAGMA table_info({table})"))).fetchall()
                existing_cols = {r[1] for r in rows}
                if col not in existing_cols:
                    await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}"))


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding an async database session."""
    factory = get_session_factory()
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def close_db() -> None:
    """Dispose the database engine on graceful shutdown."""
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
        _engine = None
        _session_factory = None
