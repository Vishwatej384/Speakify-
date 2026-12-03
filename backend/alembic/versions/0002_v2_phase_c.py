"""Phase C schema additions: workspace notes/agenda, facts, decisions, bookmarks, revisions.

Revision ID: 0002_v2_phase_c
Revises: 0001_v2_schema
Create Date: 2026-12-04 00:52:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op
from app.database import models as _models  # noqa: F401
from app.database.engine import Base

revision: str = "0002_v2_phase_c"
down_revision: str | Sequence[str] | None = "0001_v2_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    Base.metadata.create_all(bind=bind, checkfirst=True)

    if "speech_sessions" in existing_tables:
        cols = {c["name"] for c in inspector.get_columns("speech_sessions")}
        if "workspace_notes" not in cols:
            op.add_column("speech_sessions", sa.Column("workspace_notes", sa.Text(), nullable=True, server_default=""))
        if "agenda_json" not in cols:
            op.add_column("speech_sessions", sa.Column("agenda_json", sa.JSON(), nullable=True))


def downgrade() -> None:
    pass
