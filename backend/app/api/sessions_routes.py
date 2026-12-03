"""Session CRUD, segment editing, speaker renaming, export, audio upload, and recordings."""

from __future__ import annotations

import asyncio
import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import av
import numpy as np
from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import (
    SegmentUpdateRequest,
    SessionCreateRequest,
    SessionUpdateRequest,
    SpeakerRenameRequest,
)
from app.audio.preprocessing import SAMPLE_RATE, AudioPreprocessor
from app.config import get_settings
from app.database.engine import get_db, get_session_factory
from app.database.models import (
    ActionItem,
    MeetingSummary,
    SpeakerProfile,
    SpeechSession,
    TranscriptRevision,
    TranscriptSegment,
    User,
    VocabularyTerm,
)
from app.diarization.diarizer import OnlineSpeakerDiarizer
from app.intelligence.extractor import extract_action_items_from_segments, generate_meeting_summary
from app.services.auth import get_current_user
from app.services.demo_seed import create_demo_session
from app.services.exporter import ExportFormat, export_session
from app.services.rooms import generate_room_code, get_room_manager
from app.services.security import rate_limit_expensive
from app.speech.language_utils import extract_critical_entities
from app.speech.transcriber import get_shared_whisper_engine
from app.translation.translator import get_translator

router = APIRouter(prefix="/api", tags=["sessions"])

# In-memory upload job status tracker
_upload_jobs: dict[str, dict] = {}
ALLOWED_AUDIO_EXTENSIONS = {".wav", ".mp3", ".m4a", ".ogg", ".webm", ".flac", ".aac"}


def _serialize_session(s: SpeechSession, segment_count: int | None = None) -> dict:
    return {
        "id": s.id,
        "title": s.title,
        "session_purpose": getattr(s, "session_purpose", "general"),
        "template_id": getattr(s, "template_id", None),
        "source_type": s.source_type,
        "status": s.status,
        "inference_mode": s.inference_mode,
        "language_mode": s.language_mode,
        "language_constraint_mode": getattr(s, "language_constraint_mode", "single"),
        "expected_languages": getattr(s, "expected_languages_json", None) or [s.language_mode if s.language_mode != "auto" else "en"],
        "primary_language": getattr(s, "primary_language", "en"),
        "expected_speaker_count": getattr(s, "expected_speaker_count", None),
        "translation_target": s.translation_target,
        "noise_suppression": s.noise_suppression,
        "diarization_enabled": s.diarization_enabled,
        "recording_consent": s.recording_consent,
        "has_recording": bool(s.recording_path and os.path.exists(s.recording_path)),
        "room_code": s.room_code,
        "is_demo": s.is_demo,
        "duration_sec": round(s.duration_sec, 2),
        "avg_latency_ms": round(s.avg_latency_ms, 1),
        "asr_backend_used": s.asr_backend_used,
        "asr_model_used": s.asr_model_used,
        "workspace_notes": getattr(s, "workspace_notes", "") or "",
        "agenda_json": getattr(s, "agenda_json", None) or [],
        "segment_count": segment_count,
        "created_at": s.created_at.isoformat() if s.created_at else None,
        "updated_at": s.updated_at.isoformat() if s.updated_at else None,
    }


def _serialize_segment(seg: TranscriptSegment) -> dict:
    return {
        "id": seg.id,
        "session_id": seg.session_id,
        "seq_index": seg.seq_index,
        "start_time": seg.start_time,
        "end_time": seg.end_time,
        "text": seg.text,
        "original_text": seg.original_text,
        "translated_text": seg.translated_text,
        "translation_language": seg.translation_language,
        "translation_uncertain": seg.translation_uncertain,
        "translation_note": seg.translation_note,
        "language": seg.language,
        "language_confidence": seg.language_confidence,
        "language_uncertain": seg.language_uncertain,
        "code_switched": seg.code_switched,
        "unexpected_script": bool(getattr(seg, "unexpected_script", False)),
        "unexpected_scripts_found": getattr(seg, "unexpected_scripts_json", None) or [],
        "speaker_label": seg.speaker_label,
        "speaker_uncertain": seg.speaker_uncertain,
        "overlapping_speech": seg.overlapping_speech,
        "confidence": seg.confidence,
        "is_final": seg.is_final,
        "is_edited": seg.is_edited,
        "entities": seg.entities_json or [],
        "words": seg.words_json or [],
        "inference_mode": seg.inference_mode,
        "preprocessing_ms": getattr(seg, "preprocessing_ms", 0.0),
        "inference_ms": seg.inference_ms,
        "e2e_latency_ms": getattr(seg, "e2e_latency_ms", 0.0),
        "snr_db": seg.snr_db,
    }


@router.get("/sessions")
async def list_sessions(
    q: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    stmt = (
        select(SpeechSession)
        .where(SpeechSession.user_id == current_user.id)
        .order_by(SpeechSession.created_at.desc())
    )
    res = await db.execute(stmt)
    sessions = res.scalars().all()
    if q:
        q_low = q.lower()
        sessions = [s for s in sessions if q_low in s.title.lower()]
    return {"sessions": [_serialize_session(s) for s in sessions]}


@router.post("/sessions", status_code=status.HTTP_201_CREATED)
async def create_session(
    payload: SessionCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    settings = get_settings()
    if settings.deployment_mode == "demo" and payload.recording_consent:
        raise HTTPException(
            status_code=403,
            detail="Public Demo Mode: persistent audio recording storage is disabled. Run Speakify locally for full recording mode.",
        )
    room_code = generate_room_code() if payload.create_room else None
    rec_path = (
        str(settings.recordings_dir / f"{uuid.uuid4()}.wav")
        if payload.recording_consent
        else None
    )
    expected_langs = [lang for lang in payload.expected_languages if lang] or [payload.primary_language]
    session = SpeechSession(
        user_id=current_user.id,
        title=payload.title.strip(),
        session_purpose=payload.session_purpose.strip() or "general",
        template_id=payload.template_id,
        source_type="live_mic",
        status="idle",
        inference_mode=payload.inference_mode,
        language_mode=payload.language_mode,
        language_constraint_mode=payload.language_constraint_mode,
        expected_languages_json=expected_langs,
        primary_language=payload.primary_language,
        expected_speaker_count=payload.expected_speaker_count,
        translation_target=payload.translation_target,
        noise_suppression=payload.noise_suppression,
        diarization_enabled=payload.diarization_enabled,
        recording_consent=payload.recording_consent,
        recording_path=rec_path,
        room_code=room_code,
        expires_at=datetime.now(UTC) + timedelta(days=settings.default_retention_days),
    )
    db.add(session)
    await db.flush()

    if room_code:
        get_room_manager().create_or_get_room(
            room_code=room_code,
            session_id=session.id,
            host_user_id=current_user.id,
            title=session.title,
        )

    return {"session": _serialize_session(session, segment_count=0)}


@router.post("/sessions/demo", status_code=status.HTTP_201_CREATED)
async def create_demo(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    session = await create_demo_session(db, current_user.id)
    return {"session": _serialize_session(session)}


@router.get("/sessions/{session_id}")
async def get_session_detail(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    res = await db.execute(
        select(SpeechSession).where(
            SpeechSession.id == session_id, SpeechSession.user_id == current_user.id
        )
    )
    session = res.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    seg_res = await db.execute(
        select(TranscriptSegment)
        .where(TranscriptSegment.session_id == session.id)
        .order_by(TranscriptSegment.seq_index)
    )
    segments = seg_res.scalars().all()

    spk_res = await db.execute(
        select(SpeakerProfile).where(SpeakerProfile.session_id == session.id)
    )
    speakers = spk_res.scalars().all()

    sum_res = await db.execute(
        select(MeetingSummary).where(MeetingSummary.session_id == session.id)
    )
    summary = sum_res.scalar_one_or_none()

    return {
        "session": _serialize_session(session, segment_count=len(segments)),
        "segments": [_serialize_segment(seg) for seg in segments],
        "speakers": [
            {
                "speaker_key": sp.speaker_key,
                "display_name": sp.display_name,
                "color_hex": sp.color_hex,
            }
            for sp in speakers
        ],
        "summary": (
            {
                "overview": summary.overview,
                "discussion_points": summary.discussion_points_json,
                "decisions": summary.decisions_json,
                "unresolved_issues": summary.unresolved_issues_json,
                "questions": summary.questions_json,
                "follow_ups": summary.follow_ups_json,
                "generator_type": summary.generator_type,
            }
            if summary
            else None
        ),
    }


@router.patch("/sessions/{session_id}")
async def update_session(
    session_id: str,
    payload: SessionUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    res = await db.execute(
        select(SpeechSession).where(
            SpeechSession.id == session_id, SpeechSession.user_id == current_user.id
        )
    )
    session = res.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    if payload.title is not None:
        session.title = payload.title.strip()
    if payload.session_purpose is not None:
        session.session_purpose = payload.session_purpose.strip() or "general"
    if payload.inference_mode is not None:
        session.inference_mode = payload.inference_mode
    if payload.language_mode is not None:
        session.language_mode = payload.language_mode
    if payload.language_constraint_mode is not None:
        session.language_constraint_mode = payload.language_constraint_mode
    if payload.expected_languages is not None:
        cleaned_langs = [lang for lang in payload.expected_languages if lang]
        session.expected_languages_json = cleaned_langs or [session.primary_language or "en"]
    if payload.primary_language is not None:
        session.primary_language = payload.primary_language
    if payload.expected_speaker_count is not None:
        session.expected_speaker_count = payload.expected_speaker_count
    if payload.translation_target is not None:
        session.translation_target = payload.translation_target or None
    if payload.noise_suppression is not None:
        session.noise_suppression = payload.noise_suppression
    await db.flush()
    return {"session": _serialize_session(session)}


@router.delete("/sessions/{session_id}")
async def delete_session(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    res = await db.execute(
        select(SpeechSession).where(
            SpeechSession.id == session_id, SpeechSession.user_id == current_user.id
        )
    )
    session = res.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    if session.recording_path and os.path.exists(session.recording_path):
        try:
            os.remove(session.recording_path)
        except OSError:
            pass
    await db.delete(session)
    await db.flush()
    return {"deleted": session_id}


@router.patch("/sessions/{session_id}/segments/{segment_id}")
async def edit_segment(
    session_id: str,
    segment_id: str,
    payload: SegmentUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    s_res = await db.execute(
        select(SpeechSession).where(
            SpeechSession.id == session_id, SpeechSession.user_id == current_user.id
        )
    )
    if not s_res.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Session not found")

    res = await db.execute(
        select(TranscriptSegment).where(
            TranscriptSegment.id == segment_id, TranscriptSegment.session_id == session_id
        )
    )
    seg = res.scalar_one_or_none()
    if not seg:
        raise HTTPException(status_code=404, detail="Segment not found")

    prev_text = seg.text
    prev_speaker = seg.speaker_label
    prev_lang = seg.language

    seg.text = payload.text.strip()
    if payload.speaker_label is not None:
        seg.speaker_label = payload.speaker_label.strip()
        seg.speaker_uncertain = False
    if payload.language is not None and payload.language.strip():
        seg.language = payload.language.strip()
        seg.language_uncertain = False
    seg.is_edited = True
    seg.confidence = max(seg.confidence, 0.99)
    seg.entities_json = extract_critical_entities(seg.text, None, 0.99)

    db.add(
        TranscriptRevision(
            segment_id=seg.id,
            session_id=session_id,
            user_id=current_user.id,
            previous_text=prev_text,
            new_text=seg.text,
            previous_speaker=prev_speaker,
            new_speaker=seg.speaker_label,
            previous_language=prev_lang,
            new_language=seg.language,
            reason=payload.reason,
            opt_in_dataset=payload.opt_in_dataset,
        )
    )
    await db.flush()
    return {"segment": _serialize_segment(seg)}


@router.post("/sessions/{session_id}/speakers")
async def rename_speaker(
    session_id: str,
    payload: SpeakerRenameRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    s_res = await db.execute(
        select(SpeechSession).where(
            SpeechSession.id == session_id, SpeechSession.user_id == current_user.id
        )
    )
    if not s_res.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Session not found")

    sp_res = await db.execute(
        select(SpeakerProfile).where(
            SpeakerProfile.session_id == session_id,
            SpeakerProfile.speaker_key == payload.speaker_key,
        )
    )
    sp = sp_res.scalar_one_or_none()
    if sp is None:
        sp = SpeakerProfile(
            session_id=session_id,
            speaker_key=payload.speaker_key,
            display_name=payload.display_name.strip(),
            color_hex=payload.color_hex or "#8B5CF6",
        )
        db.add(sp)
    else:
        sp.display_name = payload.display_name.strip()
        if payload.color_hex:
            sp.color_hex = payload.color_hex

    # Update segments currently assigned to speaker_key
    seg_res = await db.execute(
        select(TranscriptSegment).where(
            TranscriptSegment.session_id == session_id,
            TranscriptSegment.speaker_label == payload.speaker_key,
        )
    )
    for seg in seg_res.scalars().all():
        seg.speaker_label = payload.display_name.strip()

    await db.flush()
    return {
        "speaker_key": sp.speaker_key,
        "display_name": sp.display_name,
        "color_hex": sp.color_hex,
    }


@router.get("/sessions/{session_id}/export")
async def export_session_endpoint(
    session_id: str,
    fmt: ExportFormat = Query(default="txt"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    detail = await get_session_detail(session_id, current_user, db)
    act_res = await db.execute(
        select(ActionItem).where(ActionItem.session_id == session_id)
    )
    actions = [
        {
            "task": a.task,
            "assignee": a.assignee,
            "deadline": a.deadline,
            "priority": a.priority,
            "status": a.status,
            "source_timestamp": a.source_timestamp,
        }
        for a in act_res.scalars().all()
    ]
    data, media_type, ext = export_session(
        session_meta=detail["session"],
        segments=detail["segments"],
        action_items=actions,
        summary=detail["summary"],
        fmt=fmt,
    )
    safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in detail["session"]["title"])[:48]
    return Response(
        content=data,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{safe_name}.{ext}"'},
    )


@router.get("/sessions/{session_id}/recording")
async def stream_recording(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    res = await db.execute(
        select(SpeechSession).where(
            SpeechSession.id == session_id, SpeechSession.user_id == current_user.id
        )
    )
    session = res.scalar_one_or_none()
    if not session or not session.recording_path or not os.path.exists(session.recording_path):
        raise HTTPException(status_code=404, detail="No consented audio recording available")
    return FileResponse(session.recording_path, media_type="audio/wav")


@router.post("/sessions/{session_id}/room")
async def ensure_session_room(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    res = await db.execute(
        select(SpeechSession).where(
            SpeechSession.id == session_id, SpeechSession.user_id == current_user.id
        )
    )
    session = res.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    if not session.room_code:
        session.room_code = generate_room_code()
        await db.flush()
    room = get_room_manager().create_or_get_room(
        room_code=session.room_code,
        session_id=session.id,
        host_user_id=current_user.id,
        title=session.title,
    )
    return {"room": room.summary()}


@router.get("/rooms")
async def list_my_rooms(current_user: User = Depends(get_current_user)) -> dict:
    return {"rooms": get_room_manager().list_rooms_for_user(current_user.id)}


def _decode_audio_to_16k_mono(file_path: Path) -> np.ndarray:
    """Decode any supported audio format to 16kHz mono float32 using PyAV."""
    container = av.open(str(file_path))
    resampler = av.AudioResampler(format="flt", layout="mono", rate=SAMPLE_RATE)
    chunks: list[np.ndarray] = []
    for frame in container.decode(audio=0):
        for resampled in resampler.resample(frame):
            arr = resampled.to_ndarray()
            chunks.append(arr.reshape(-1).astype(np.float32))
    container.close()
    if not chunks:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(chunks)


async def _process_uploaded_file_job(
    job_id: str,
    session_id: str,
    user_id: str,
    file_path: Path,
    language_mode: str,
    translation_target: str | None,
    noise_suppression: bool,
) -> None:
    factory = get_session_factory()
    try:
        _upload_jobs[job_id]["status"] = "decoding"
        _upload_jobs[job_id]["progress"] = 10
        audio = await asyncio.to_thread(_decode_audio_to_16k_mono, file_path)
        if audio.size == 0:
            raise ValueError("Decoded audio stream is empty")

        duration_sec = len(audio) / SAMPLE_RATE
        pre = AudioPreprocessor()
        diarizer = OnlineSpeakerDiarizer()
        whisper = get_shared_whisper_engine()
        translator = get_translator()

        async with factory() as db:
            vocab_res = await db.execute(
                select(VocabularyTerm.term).where(VocabularyTerm.user_id == user_id)
            )
            vocab_terms = [row[0] for row in vocab_res.all()]
            prompt = ", ".join(vocab_terms[:40]) if vocab_terms else None

            win_samples = int(5.0 * SAMPLE_RATE)
            total_windows = max(1, (len(audio) + win_samples - 1) // win_samples)
            created_segs: list[dict] = []

            _upload_jobs[job_id]["status"] = "transcribing"
            for idx in range(total_windows):
                s_idx = idx * win_samples
                e_idx = min(len(audio), s_idx + win_samples)
                chunk = audio[s_idx:e_idx]
                proc, metrics = pre.process(chunk, noise_suppression=noise_suppression)
                if not metrics.is_speech and metrics.rms < 0.006:
                    _upload_jobs[job_id]["progress"] = 15 + int(75 * (idx + 1) / total_windows)
                    continue

                res = await asyncio.to_thread(
                    whisper.transcribe,
                    proc,
                    language=language_mode,
                    beam_size=3,
                    initial_prompt=prompt,
                    snr_db=metrics.snr_db,
                )
                if res.text:
                    attrib = diarizer.assign_speaker(
                        proc, overlapping_speech=metrics.overlapping_speech
                    )
                    tr_text = None
                    tr_uncertain = False
                    tr_note = None
                    if translation_target:
                        tr = await translator.translate(
                            res.text,
                            source_lang=res.language,
                            target_lang=translation_target,
                            code_switched=res.code_switched,
                        )
                        tr_text = tr.translated_text
                        tr_uncertain = tr.uncertain
                        tr_note = tr.note

                    seg = TranscriptSegment(
                        session_id=session_id,
                        seq_index=len(created_segs),
                        start_time=round(s_idx / SAMPLE_RATE, 2),
                        end_time=round(e_idx / SAMPLE_RATE, 2),
                        text=res.text,
                        original_text=res.text,
                        translated_text=tr_text,
                        translation_language=translation_target,
                        translation_uncertain=tr_uncertain,
                        translation_note=tr_note,
                        language=res.language,
                        language_confidence=res.language_confidence,
                        language_uncertain=res.language_uncertain,
                        code_switched=res.code_switched,
                        speaker_label=attrib.speaker_label,
                        speaker_uncertain=attrib.speaker_uncertain,
                        overlapping_speech=metrics.overlapping_speech,
                        confidence=res.confidence,
                        is_final=True,
                        entities_json=res.entities,
                        words_json=res.words,
                        inference_mode="accuracy",
                        inference_ms=res.inference_ms,
                        snr_db=metrics.snr_db,
                    )
                    db.add(seg)
                    created_segs.append(
                        {
                            "text": res.text,
                            "speaker_label": attrib.speaker_label,
                            "start_time": round(s_idx / SAMPLE_RATE, 2),
                            "end_time": round(e_idx / SAMPLE_RATE, 2),
                            "language": res.language,
                        }
                    )
                _upload_jobs[job_id]["progress"] = 15 + int(75 * (idx + 1) / total_windows)

            # Generate summary & action items asynchronously
            if created_segs:
                summary_data = await generate_meeting_summary(created_segs)
                db.add(
                    MeetingSummary(
                        session_id=session_id,
                        overview=summary_data["overview"],
                        discussion_points_json=summary_data["discussion_points"],
                        decisions_json=summary_data["decisions"],
                        unresolved_issues_json=summary_data["unresolved_issues"],
                        questions_json=summary_data["questions"],
                        follow_ups_json=summary_data["follow_ups"],
                        generator_type=summary_data["generator_type"],
                    )
                )
                for act in extract_action_items_from_segments(created_segs):
                    db.add(
                        ActionItem(
                            session_id=session_id,
                            user_id=user_id,
                            task=act.task,
                            assignee=act.assignee,
                            deadline=act.deadline,
                            priority=act.priority,
                            status="pending_confirmation",
                            source_timestamp=act.source_timestamp,
                            source_quote=act.source_quote,
                        )
                    )

            s_res = await db.execute(select(SpeechSession).where(SpeechSession.id == session_id))
            sess = s_res.scalar_one_or_none()
            if sess:
                sess.status = "completed"
                sess.duration_sec = round(duration_sec, 2)
                sess.asr_backend_used = whisper.backend
                sess.asr_model_used = whisper.model_size
            await db.commit()

        _upload_jobs[job_id]["status"] = "completed"
        _upload_jobs[job_id]["progress"] = 100
    except Exception as exc:
        _upload_jobs[job_id]["status"] = "failed"
        _upload_jobs[job_id]["error"] = str(exc)
        async with factory() as db:
            s_res = await db.execute(select(SpeechSession).where(SpeechSession.id == session_id))
            sess = s_res.scalar_one_or_none()
            if sess:
                sess.status = "failed"
                await db.commit()


@router.post("/upload", status_code=status.HTTP_202_ACCEPTED, dependencies=[Depends(rate_limit_expensive)])
async def upload_audio_file(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    title: str = Form(default="Uploaded Audio"),
    language_mode: str = Form(default="auto"),
    translation_target: str | None = Form(default=None),
    noise_suppression: bool = Form(default=True),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    settings = get_settings()
    if settings.deployment_mode == "demo":
        raise HTTPException(
            status_code=403,
            detail="Public Demo Mode: audio file uploads are disabled on shared demos. Run Speakify locally to upload recordings.",
        )
    filename = file.filename or "audio.wav"
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_AUDIO_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported audio type '{ext}'. Allowed: {', '.join(sorted(ALLOWED_AUDIO_EXTENSIONS))}",
        )

    raw_bytes = await file.read()
    max_bytes = settings.max_upload_mb * 1024 * 1024
    if len(raw_bytes) == 0 or len(raw_bytes) > max_bytes:
        raise HTTPException(
            status_code=400,
            detail=f"File must be between 1 byte and {settings.max_upload_mb} MB",
        )

    safe_name = f"{uuid.uuid4()}{ext}"
    dest_path = settings.uploads_dir / safe_name
    dest_path.write_bytes(raw_bytes)

    session = SpeechSession(
        user_id=current_user.id,
        title=title.strip() or Path(filename).stem,
        source_type="file_upload",
        status="live",
        inference_mode="accuracy",
        language_mode=language_mode,
        translation_target=translation_target or None,
        noise_suppression=noise_suppression,
        recording_consent=True,
        recording_path=str(dest_path),
    )
    db.add(session)
    await db.flush()

    job_id = str(uuid.uuid4())
    _upload_jobs[job_id] = {
        "job_id": job_id,
        "user_id": current_user.id,
        "session_id": session.id,
        "status": "queued",
        "progress": 5,
        "error": None,
    }
    background_tasks.add_task(
        _process_uploaded_file_job,
        job_id,
        session.id,
        current_user.id,
        dest_path,
        language_mode,
        translation_target or None,
        noise_suppression,
    )
    public_job = {k: v for k, v in _upload_jobs[job_id].items() if k != "user_id"}
    return {"job": public_job, "session": _serialize_session(session)}


@router.get("/upload/{job_id}")
async def get_upload_status(
    job_id: str,
    current_user: User = Depends(get_current_user),
) -> dict:
    job = _upload_jobs.get(job_id)
    if not job or job.get("user_id") != current_user.id:
        raise HTTPException(status_code=404, detail="Upload job not found")
    return {"job": {k: v for k, v in job.items() if k != "user_id"}}
