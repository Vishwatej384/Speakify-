"""SQLAlchemy ORM models for Speakify."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.engine import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _uuid() -> str:
    return str(uuid.uuid4())


class User(Base):
    """Local user account for authentication and per-user data isolation."""

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    username: Mapped[str] = mapped_column(String(80), unique=True, index=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="member")
    preferred_language: Mapped[str] = mapped_column(String(16), default="en")
    preferred_theme: Mapped[str] = mapped_column(String(16), default="dark")
    default_mode: Mapped[str] = mapped_column(String(24), default="balanced")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    sessions: Mapped[list[SpeechSession]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    vocabulary_terms: Mapped[list[VocabularyTerm]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    privacy_settings: Mapped[PrivacySetting | None] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )


class PrivacySetting(Base):
    """Per-user privacy, consent, and transcript retention configuration."""

    __tablename__ = "privacy_settings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    offline_only: Mapped[bool] = mapped_column(Boolean, default=True)
    recording_enabled_by_default: Mapped[bool] = mapped_column(Boolean, default=False)
    retention_days: Mapped[int] = mapped_column(Integer, default=30)
    allow_telemetry: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    user: Mapped[User] = relationship(back_populates="privacy_settings")


class SpeechSession(Base):
    """A live captioning, uploaded audio, or demonstration session."""

    __tablename__ = "speech_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="Untitled Session")
    session_purpose: Mapped[str] = mapped_column(String(120), default="general")
    template_id: Mapped[str | None] = mapped_column(String(48), nullable=True)
    source_type: Mapped[str] = mapped_column(String(24), default="live_mic")  # live_mic | file_upload | demo
    status: Mapped[str] = mapped_column(String(24), default="idle")  # idle | live | paused | completed | failed
    inference_mode: Mapped[str] = mapped_column(String(24), default="balanced")  # fast | balanced | precision | fixed
    language_mode: Mapped[str] = mapped_column(String(16), default="en")  # en | te | hi | ta | auto
    language_constraint_mode: Mapped[str] = mapped_column(String(24), default="single")  # single | constrained_multi | unrestricted
    expected_languages_json: Mapped[list] = mapped_column(JSON, default=lambda: ["en"])
    primary_language: Mapped[str] = mapped_column(String(16), default="en")
    expected_speaker_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    translation_target: Mapped[str | None] = mapped_column(String(16), nullable=True)
    noise_suppression: Mapped[bool] = mapped_column(Boolean, default=True)
    diarization_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    recording_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    recording_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    room_code: Mapped[str | None] = mapped_column(String(16), unique=True, nullable=True, index=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    duration_sec: Mapped[float] = mapped_column(Float, default=0.0)
    avg_latency_ms: Mapped[float] = mapped_column(Float, default=0.0)
    asr_backend_used: Mapped[str] = mapped_column(String(48), default="auto")
    asr_model_used: Mapped[str] = mapped_column(String(64), default="small")
    workspace_notes: Mapped[str] = mapped_column(Text, default="")
    agenda_json: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped[User] = relationship(back_populates="sessions")
    segments: Mapped[list[TranscriptSegment]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="TranscriptSegment.seq_index",
    )
    speakers: Mapped[list[SpeakerProfile]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )
    action_items: Mapped[list[ActionItem]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )
    summary: Mapped[MeetingSummary | None] = relationship(
        back_populates="session", uselist=False, cascade="all, delete-orphan"
    )


class TranscriptSegment(Base):
    """Individual timestamped caption turn with confidence, speaker, and translation."""

    __tablename__ = "transcript_segments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    session_id: Mapped[str] = mapped_column(
        ForeignKey("speech_sessions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    seq_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    start_time: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    end_time: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    original_text: Mapped[str] = mapped_column(Text, nullable=False)
    translated_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    translation_language: Mapped[str | None] = mapped_column(String(16), nullable=True)
    translation_uncertain: Mapped[bool] = mapped_column(Boolean, default=False)
    translation_note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    language: Mapped[str] = mapped_column(String(16), default="en")
    language_confidence: Mapped[float] = mapped_column(Float, default=0.0)
    language_uncertain: Mapped[bool] = mapped_column(Boolean, default=False)
    code_switched: Mapped[bool] = mapped_column(Boolean, default=False)
    unexpected_script: Mapped[bool] = mapped_column(Boolean, default=False)
    unexpected_scripts_json: Mapped[list] = mapped_column(JSON, default=list)
    speaker_label: Mapped[str] = mapped_column(String(64), default="Speaker 1")
    speaker_uncertain: Mapped[bool] = mapped_column(Boolean, default=False)
    overlapping_speech: Mapped[bool] = mapped_column(Boolean, default=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    is_final: Mapped[bool] = mapped_column(Boolean, default=True)
    is_edited: Mapped[bool] = mapped_column(Boolean, default=False)
    entities_json: Mapped[list] = mapped_column(JSON, default=list)
    words_json: Mapped[list] = mapped_column(JSON, default=list)
    inference_mode: Mapped[str] = mapped_column(String(24), default="balanced")
    preprocessing_ms: Mapped[float] = mapped_column(Float, default=0.0)
    inference_ms: Mapped[float] = mapped_column(Float, default=0.0)
    e2e_latency_ms: Mapped[float] = mapped_column(Float, default=0.0)
    snr_db: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    session: Mapped[SpeechSession] = relationship(back_populates="segments")


class SpeakerProfile(Base):
    """Per-session speaker label mapping (manual participant naming + color)."""

    __tablename__ = "speaker_profiles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    session_id: Mapped[str] = mapped_column(
        ForeignKey("speech_sessions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    speaker_key: Mapped[str] = mapped_column(String(64), nullable=False)
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    color_hex: Mapped[str] = mapped_column(String(16), default="#8B5CF6")

    session: Mapped[SpeechSession] = relationship(back_populates="speakers")


class ActionItem(Base):
    """Structured action item extracted from a transcript session."""

    __tablename__ = "action_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    session_id: Mapped[str] = mapped_column(
        ForeignKey("speech_sessions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    task: Mapped[str] = mapped_column(Text, nullable=False)
    assignee: Mapped[str] = mapped_column(String(120), default="Unspecified")
    deadline: Mapped[str] = mapped_column(String(120), default="Unspecified")
    priority: Mapped[str] = mapped_column(String(24), default="medium")  # low | medium | high
    status: Mapped[str] = mapped_column(String(32), default="pending_confirmation")
    source_timestamp: Mapped[float] = mapped_column(Float, default=0.0)
    source_quote: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    session: Mapped[SpeechSession] = relationship(back_populates="action_items")


class MeetingSummary(Base):
    """Structured meeting summary with transcript timestamp citations."""

    __tablename__ = "meeting_summaries"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    session_id: Mapped[str] = mapped_column(
        ForeignKey("speech_sessions.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    overview: Mapped[str] = mapped_column(Text, default="")
    discussion_points_json: Mapped[list] = mapped_column(JSON, default=list)
    decisions_json: Mapped[list] = mapped_column(JSON, default=list)
    unresolved_issues_json: Mapped[list] = mapped_column(JSON, default=list)
    questions_json: Mapped[list] = mapped_column(JSON, default=list)
    follow_ups_json: Mapped[list] = mapped_column(JSON, default=list)
    generator_type: Mapped[str] = mapped_column(String(32), default="extractive")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    session: Mapped[SpeechSession] = relationship(back_populates="summary")


class VocabularyTerm(Base):
    """Personalized vocabulary terms for speech recognition contextual prompting."""

    __tablename__ = "vocabulary_terms"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    term: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(32), default="technical")
    language: Mapped[str] = mapped_column(String(16), default="en")
    phonetic_hint: Mapped[str | None] = mapped_column(String(160), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    user: Mapped[User] = relationship(back_populates="vocabulary_terms")


class BenchmarkRun(Base):
    """Stored experimental benchmark run with real evaluation measurements."""

    __tablename__ = "benchmark_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    experiment_type: Mapped[str] = mapped_column(String(64), nullable=False)
    is_synthetic_fixture: Mapped[bool] = mapped_column(Boolean, default=False)
    config_json: Mapped[dict] = mapped_column(JSON, default=dict)
    metrics_json: Mapped[dict] = mapped_column(JSON, default=dict)
    hardware_json: Mapped[dict] = mapped_column(JSON, default=dict)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class ImportantFact(Base):
    """Live or extracted critical fact (task, date, amount, commitment, question, person)."""

    __tablename__ = "important_facts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    session_id: Mapped[str] = mapped_column(
        ForeignKey("speech_sessions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    category: Mapped[str] = mapped_column(String(32), default="commitment")
    text: Mapped[str] = mapped_column(Text, nullable=False)
    speaker_label: Mapped[str] = mapped_column(String(64), default="Speaker 1")
    source_timestamp: Mapped[float] = mapped_column(Float, default=0.0)
    source_quote: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(24), default="pending")  # pending | confirmed | rejected
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class DecisionRecord(Base):
    """Dedicated structured Decision Log entry distinct from Action Items."""

    __tablename__ = "decisions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    session_id: Mapped[str] = mapped_column(
        ForeignKey("speech_sessions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    speaker_label: Mapped[str] = mapped_column(String(64), default="Speaker 1")
    source_timestamp: Mapped[float] = mapped_column(Float, default=0.0)
    source_quote: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(24), default="pending")  # pending | confirmed | rejected
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class SessionBookmark(Base):
    """Manual or auto-suggested timestamp bookmark with notes inside a session."""

    __tablename__ = "bookmarks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    session_id: Mapped[str] = mapped_column(
        ForeignKey("speech_sessions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    segment_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    timestamp: Mapped[float] = mapped_column(Float, default=0.0)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    note: Mapped[str] = mapped_column(Text, default="")
    bookmark_type: Mapped[str] = mapped_column(String(32), default="manual")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class TranscriptRevision(Base):
    """Audit trail of manual transcript corrections + opt-in local dataset flags."""

    __tablename__ = "transcript_revisions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    segment_id: Mapped[str] = mapped_column(
        ForeignKey("transcript_segments.id", ondelete="CASCADE"), index=True, nullable=False
    )
    session_id: Mapped[str] = mapped_column(
        ForeignKey("speech_sessions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    previous_text: Mapped[str] = mapped_column(Text, nullable=False)
    new_text: Mapped[str] = mapped_column(Text, nullable=False)
    previous_speaker: Mapped[str] = mapped_column(String(64), default="Speaker 1")
    new_speaker: Mapped[str] = mapped_column(String(64), default="Speaker 1")
    previous_language: Mapped[str] = mapped_column(String(16), default="en")
    new_language: Mapped[str] = mapped_column(String(16), default="en")
    reason: Mapped[str] = mapped_column(String(120), default="manual_edit")
    opt_in_dataset: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
