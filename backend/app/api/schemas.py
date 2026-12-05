"""Pydantic v2 request and response schemas for Speakify API."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class SignupRequest(BaseModel):
    email: str = Field(min_length=4, max_length=255)
    username: str = Field(min_length=3, max_length=50, pattern=r"^[a-zA-Z0-9_.-]+$")
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=8, max_length=128)
    preferred_language: str = Field(default="en", max_length=16)

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        if "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError("Please provide a valid email address")
        return v.strip().lower()


class LoginRequest(BaseModel):
    identifier: str = Field(min_length=2, max_length=255)  # email or username
    password: str = Field(min_length=1, max_length=128)


class ProfileUpdateRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    preferred_language: str | None = Field(default=None, max_length=16)
    preferred_theme: Literal["dark", "light", "high-contrast"] | None = None
    default_mode: Literal[
        "fast",
        "balanced",
        "precision",
        "high_accuracy_recording",
        "adaptive",
        "accuracy",
        "fixed",
    ] | None = None


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class PrivacyUpdateRequest(BaseModel):
    offline_only: bool | None = None
    recording_enabled_by_default: bool | None = None
    retention_days: int | None = Field(default=None, ge=1, le=3650)
    allow_telemetry: bool | None = None


class SessionCreateRequest(BaseModel):
    title: str = Field(default="Live Caption Session", min_length=1, max_length=200)
    session_purpose: str = Field(default="general", max_length=120)
    template_id: str | None = Field(default=None, max_length=48)
    inference_mode: Literal[
        "fast",
        "balanced",
        "precision",
        "high_accuracy_recording",
        "adaptive",
        "accuracy",
        "fixed",
    ] = "balanced"
    language_mode: str = Field(default="en", max_length=16)
    language_constraint_mode: Literal["single", "constrained_multi", "unrestricted"] = "single"
    expected_languages: list[str] = Field(default_factory=lambda: ["en"])
    primary_language: str = Field(default="en", max_length=16)
    expected_speaker_count: int | None = Field(default=None, ge=1, le=20)
    translation_target: str | None = Field(default=None, max_length=16)
    noise_suppression: bool = True
    diarization_enabled: bool = True
    recording_consent: bool = False
    create_room: bool = False


class SessionUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    session_purpose: str | None = Field(default=None, max_length=120)
    inference_mode: Literal[
        "fast",
        "balanced",
        "precision",
        "high_accuracy_recording",
        "adaptive",
        "accuracy",
        "fixed",
    ] | None = None
    language_mode: str | None = Field(default=None, max_length=16)
    language_constraint_mode: Literal["single", "constrained_multi", "unrestricted"] | None = None
    expected_languages: list[str] | None = None
    primary_language: str | None = Field(default=None, max_length=16)
    expected_speaker_count: int | None = Field(default=None, ge=1, le=20)
    translation_target: str | None = Field(default=None, max_length=16)
    noise_suppression: bool | None = None


class SegmentUpdateRequest(BaseModel):
    text: str = Field(min_length=1, max_length=5000)
    speaker_label: str | None = Field(default=None, max_length=64)
    language: str | None = Field(default=None, max_length=16)
    reason: str = Field(default="manual_edit", max_length=120)
    opt_in_dataset: bool = False


class SpeakerRenameRequest(BaseModel):
    speaker_key: str = Field(min_length=1, max_length=64)
    display_name: str = Field(min_length=1, max_length=80)
    color_hex: str | None = Field(default=None, max_length=16)


class ActionItemCreateRequest(BaseModel):
    session_id: str
    task: str = Field(min_length=2, max_length=500)
    assignee: str = Field(default="Unspecified", max_length=120)
    deadline: str = Field(default="Unspecified", max_length=120)
    priority: Literal["low", "medium", "high"] = "medium"


class ActionItemUpdateRequest(BaseModel):
    task: str | None = Field(default=None, min_length=2, max_length=500)
    assignee: str | None = Field(default=None, max_length=120)
    deadline: str | None = Field(default=None, max_length=120)
    priority: Literal["low", "medium", "high"] | None = None
    status: Literal["pending_confirmation", "in_progress", "completed"] | None = None


class ChatQuestionRequest(BaseModel):
    question: str = Field(min_length=2, max_length=1000)
    session_id: str | None = None
    speaker_filter: str | None = None


class VocabularyCreateRequest(BaseModel):
    term: str = Field(min_length=1, max_length=160)
    category: Literal["participant", "college", "project", "technical", "regional", "phrase"] = "technical"
    language: str = Field(default="en", max_length=16)
    phonetic_hint: str | None = Field(default=None, max_length=160)


class BenchmarkExperimentRequest(BaseModel):
    experiment_type: Literal[
        "fixed_vs_adaptive",
        "fast_vs_balanced_vs_precision",
        "noise_suppression_ablation",
        "vocabulary_ablation",
        "code_switched_vs_monolingual",
    ]
    noise_snr_db: float = Field(default=6.0, ge=-5.0, le=35.0)
    notes: str = Field(default="", max_length=500)


class UserResponse(BaseModel):
    id: str
    email: str
    username: str
    full_name: str
    role: str
    preferred_language: str
    preferred_theme: str
    default_mode: str
    created_at: datetime

    model_config = {"from_attributes": True}
