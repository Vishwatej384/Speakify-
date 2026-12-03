"""Initial V2 idempotent baseline schema for SQLite and PostgreSQL.

Revision ID: 0001_v2_schema
Revises:
Create Date: 2026-12-04 00:48:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op
from app.database import models as _models  # noqa: F401
from app.database.engine import Base

revision: str = "0001_v2_schema"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    # Create any missing tables idempotently so both blank DBs and upgraded V1 DBs succeed.
    Base.metadata.create_all(bind=bind, checkfirst=True)

    if "speech_sessions" in existing_tables:
        sess_cols = {col["name"] for col in inspector.get_columns("speech_sessions")}
        v2_session_cols = [
            ("session_purpose", sa.String(length=120), "general"),
            ("template_id", sa.String(length=48), None),
            ("language_constraint_mode", sa.String(length=24), "single"),
            ("expected_languages_json", sa.JSON(), None),
            ("primary_language", sa.String(length=16), "en"),
            ("expected_speaker_count", sa.Integer(), None),
        ]
        for col_name, col_type, default_val in v2_session_cols:
            if col_name not in sess_cols:
                op.add_column(
                    "speech_sessions",
                    sa.Column(col_name, col_type, nullable=True, server_default=default_val),
                )

    if "transcript_segments" in existing_tables:
        seg_cols = {col["name"] for col in inspector.get_columns("transcript_segments")}
        v2_seg_cols = [
            ("unexpected_script", sa.Boolean(), sa.text("0")),
            ("unexpected_scripts_json", sa.JSON(), None),
            ("preprocessing_ms", sa.Float(), sa.text("0")),
            ("e2e_latency_ms", sa.Float(), sa.text("0")),
        ]
        for col_name, col_type, default_val in v2_seg_cols:
            if col_name not in seg_cols:
                op.add_column(
                    "transcript_segments",
                    sa.Column(col_name, col_type, nullable=True, server_default=default_val),
                )


def downgrade() -> None:
    # Destructive downgrade intentionally omitted to preserve local user transcripts.
    pass
