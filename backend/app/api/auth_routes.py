"""Authentication, user profile, and privacy management endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import (
    LoginRequest,
    PasswordChangeRequest,
    PrivacyUpdateRequest,
    ProfileUpdateRequest,
    SignupRequest,
    UserResponse,
)
from app.database.engine import get_db
from app.database.models import PrivacySetting, SpeechSession, User
from app.services.auth import (
    create_access_token,
    create_user_account,
    get_current_user,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/api", tags=["auth-privacy"])


@router.post("/auth/signup", status_code=status.HTTP_201_CREATED)
async def signup(payload: SignupRequest, db: AsyncSession = Depends(get_db)) -> dict:
    user = await create_user_account(
        db,
        email=payload.email,
        username=payload.username,
        full_name=payload.full_name,
        password=payload.password,
        preferred_language=payload.preferred_language,
    )
    token = create_access_token(user.id, user.username)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": UserResponse.model_validate(user).model_dump(mode="json"),
    }


@router.post("/auth/login")
async def login(payload: LoginRequest, db: AsyncSession = Depends(get_db)) -> dict:
    ident = payload.identifier.strip().lower()
    result = await db.execute(
        select(User).where((User.email == ident) | (User.username == ident))
    )
    user = result.scalar_one_or_none()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email/username or password",
        )
    token = create_access_token(user.id, user.username)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": UserResponse.model_validate(user).model_dump(mode="json"),
    }


@router.get("/auth/me")
async def get_me(current_user: User = Depends(get_current_user)) -> dict:
    return {"user": UserResponse.model_validate(current_user).model_dump(mode="json")}


@router.patch("/auth/profile")
async def update_profile(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if payload.full_name is not None:
        current_user.full_name = payload.full_name.strip()
    if payload.preferred_language is not None:
        current_user.preferred_language = payload.preferred_language
    if payload.preferred_theme is not None:
        current_user.preferred_theme = payload.preferred_theme
    if payload.default_mode is not None:
        current_user.default_mode = payload.default_mode
    await db.flush()
    return {"user": UserResponse.model_validate(current_user).model_dump(mode="json")}


@router.post("/auth/password")
async def change_password(
    payload: PasswordChangeRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    current_user.password_hash = hash_password(payload.new_password)
    await db.flush()
    return {"status": "password_updated"}


@router.get("/privacy")
async def get_privacy(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    res = await db.execute(select(PrivacySetting).where(PrivacySetting.user_id == current_user.id))
    setting = res.scalar_one_or_none()
    if setting is None:
        setting = PrivacySetting(user_id=current_user.id)
        db.add(setting)
        await db.flush()
    return {
        "offline_only": setting.offline_only,
        "recording_enabled_by_default": setting.recording_enabled_by_default,
        "retention_days": setting.retention_days,
        "allow_telemetry": setting.allow_telemetry,
    }


@router.patch("/privacy")
async def update_privacy(
    payload: PrivacyUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    res = await db.execute(select(PrivacySetting).where(PrivacySetting.user_id == current_user.id))
    setting = res.scalar_one_or_none()
    if setting is None:
        setting = PrivacySetting(user_id=current_user.id)
        db.add(setting)
    if payload.offline_only is not None:
        setting.offline_only = payload.offline_only
    if payload.recording_enabled_by_default is not None:
        setting.recording_enabled_by_default = payload.recording_enabled_by_default
    if payload.retention_days is not None:
        setting.retention_days = payload.retention_days
    if payload.allow_telemetry is not None:
        setting.allow_telemetry = payload.allow_telemetry
    await db.flush()
    return {
        "offline_only": setting.offline_only,
        "recording_enabled_by_default": setting.recording_enabled_by_default,
        "retention_days": setting.retention_days,
        "allow_telemetry": setting.allow_telemetry,
    }


@router.delete("/privacy/all-sessions")
async def delete_all_local_sessions(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Delete all sessions and associated recordings belonging to the authenticated user."""
    res = await db.execute(select(SpeechSession).where(SpeechSession.user_id == current_user.id))
    sessions = res.scalars().all()
    import os

    for s in sessions:
        if s.recording_path and os.path.exists(s.recording_path):
            try:
                os.remove(s.recording_path)
            except OSError:
                pass
    await db.execute(delete(SpeechSession).where(SpeechSession.user_id == current_user.id))
    await db.flush()
    return {"deleted_sessions": len(sessions)}
