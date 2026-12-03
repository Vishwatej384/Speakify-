"""Phase C API routes: Important Facts, Decision Log, Catch Me Up, Bookmarks, Timeline, Revisions, Study Mode, Workspace, and Session Comparison."""

from __future__ import annotations

import json
import uuid
from typing import Literal

import numpy as np
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audio.preprocessing import SAMPLE_RATE, AudioPreprocessor
from app.database.engine import get_db
from app.database.models import (
    ActionItem,
    DecisionRecord,
    ImportantFact,
    SessionBookmark,
    SpeakerProfile,
    SpeechSession,
    TranscriptRevision,
    TranscriptSegment,
    User,
)
from app.diarization.diarizer import compute_speaker_stats, extract_speaker_embedding
from app.export.ics_exporter import build_ics_calendar
from app.intelligence.rag_eval import evaluate_default_bilingual_suite
from app.intelligence.study_and_catchup import (
    export_study_markdown,
    export_study_pdf,
    generate_catch_up,
    generate_study_materials,
)
from app.services.auth import get_current_user

router = APIRouter(prefix="/api", tags=["v2-intelligence"])


class FactCreateRequest(BaseModel):
    category: Literal["task", "date", "amount", "commitment", "question", "person"] = "commitment"
    text: str = Field(min_length=2, max_length=1000)
    speaker_label: str = Field(default="Speaker 1", max_length=64)
    source_timestamp: float = 0.0
    source_quote: str = ""


class FactUpdateRequest(BaseModel):
    text: str | None = Field(default=None, min_length=2, max_length=1000)
    category: Literal["task", "date", "amount", "commitment", "question", "person"] | None = None
    status: Literal["pending", "confirmed", "rejected"] | None = None


class DecisionCreateRequest(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    description: str = Field(min_length=2, max_length=2000)
    speaker_label: str = Field(default="Speaker 1", max_length=64)
    source_timestamp: float = 0.0
    source_quote: str = ""


class DecisionUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, min_length=2, max_length=2000)
    status: Literal["pending", "confirmed", "rejected"] | None = None


class CatchUpRequest(BaseModel):
    window_minutes: float | None = Field(default=5.0, ge=0.25, le=240.0)
    start_sec: float | None = Field(default=None, ge=0.0)
    end_sec: float | None = Field(default=None, ge=0.0)


class BookmarkCreateRequest(BaseModel):
    segment_id: str | None = None
    timestamp: float = 0.0
    title: str = Field(min_length=1, max_length=200)
    note: str = Field(default="", max_length=2000)
    bookmark_type: Literal["manual", "auto_important", "question", "decision"] = "manual"


class WorkspaceUpdateRequest(BaseModel):
    workspace_notes: str | None = None
    agenda: list[dict] | None = None


async def _require_session(db: AsyncSession, session_id: str, user_id: str) -> SpeechSession:
    res = await db.execute(
        select(SpeechSession).where(
            SpeechSession.id == session_id, SpeechSession.user_id == user_id
        )
    )
    sess = res.scalar_one_or_none()
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found")
    return sess


def _serialize_fact(f: ImportantFact) -> dict:
    return {
        "id": f.id,
        "session_id": f.session_id,
        "category": f.category,
        "text": f.text,
        "speaker_label": f.speaker_label,
        "source_timestamp": f.source_timestamp,
        "source_quote": f.source_quote,
        "status": f.status,
        "created_at": f.created_at.isoformat() if f.created_at else None,
    }


def _serialize_decision(d: DecisionRecord) -> dict:
    return {
        "id": d.id,
        "session_id": d.session_id,
        "title": d.title,
        "description": d.description,
        "speaker_label": d.speaker_label,
        "source_timestamp": d.source_timestamp,
        "source_quote": d.source_quote,
        "status": d.status,
        "created_at": d.created_at.isoformat() if d.created_at else None,
    }


# ---------- Session Comparison (registered before dynamic /sessions/{id} routes) ----------


@router.get("/sessions/compare")
async def compare_sessions(
    a: str = Query(..., description="First session ID"),
    b: str = Query(..., description="Second session ID"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    sa_obj = await _require_session(db, a, current_user.id)
    sb_obj = await _require_session(db, b, current_user.id)

    async def _summarize(sess: SpeechSession) -> dict:
        segs = (
            await db.execute(
                select(TranscriptSegment)
                .where(TranscriptSegment.session_id == sess.id)
                .order_by(TranscriptSegment.seq_index)
            )
        ).scalars().all()
        decs = (
            await db.execute(select(DecisionRecord).where(DecisionRecord.session_id == sess.id))
        ).scalars().all()
        acts = (
            await db.execute(select(ActionItem).where(ActionItem.session_id == sess.id))
        ).scalars().all()
        revs = (
            await db.execute(
                select(TranscriptRevision).where(TranscriptRevision.session_id == sess.id)
            )
        ).scalars().all()

        seg_dicts = [
            {
                "speaker_label": s.speaker_label,
                "start_time": s.start_time,
                "end_time": s.end_time,
                "overlapping_speech": s.overlapping_speech,
                "language": s.language,
            }
            for s in segs
        ]
        lang_counts: dict[str, int] = {}
        for s in segs:
            lang_counts[s.language] = lang_counts.get(s.language, 0) + 1
        avg_inf = round(sum(s.inference_ms for s in segs) / max(len(segs), 1), 1)
        avg_e2e = round(sum(getattr(s, "e2e_latency_ms", 0.0) for s in segs) / max(len(segs), 1), 1)

        return {
            "id": sess.id,
            "title": sess.title,
            "duration_sec": sess.duration_sec,
            "inference_mode": sess.inference_mode,
            "segment_count": len(segs),
            "language_distribution": lang_counts,
            "speaker_stats": compute_speaker_stats(seg_dicts),
            "decision_count": len(decs),
            "confirmed_decisions": sum(1 for d in decs if d.status == "confirmed"),
            "action_count": len(acts),
            "completed_actions": sum(1 for act in acts if act.status == "completed"),
            "correction_count": len(revs),
            "avg_inference_ms": avg_inf,
            "avg_e2e_latency_ms": avg_e2e,
        }

    return {"left": await _summarize(sa_obj), "right": await _summarize(sb_obj)}


# ---------- Live / Saved Important Facts ----------


@router.get("/sessions/{session_id}/facts")
async def list_facts(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await _require_session(db, session_id, current_user.id)
    rows = (
        await db.execute(
            select(ImportantFact)
            .where(ImportantFact.session_id == session_id)
            .order_by(ImportantFact.source_timestamp, ImportantFact.created_at)
        )
    ).scalars().all()
    return {"facts": [_serialize_fact(f) for f in rows]}


@router.post("/sessions/{session_id}/facts", status_code=201)
async def create_fact(
    session_id: str,
    payload: FactCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await _require_session(db, session_id, current_user.id)
    fact = ImportantFact(
        session_id=session_id,
        user_id=current_user.id,
        category=payload.category,
        text=payload.text.strip(),
        speaker_label=payload.speaker_label,
        source_timestamp=payload.source_timestamp,
        source_quote=payload.source_quote or payload.text.strip(),
        status="confirmed",
    )
    db.add(fact)
    await db.flush()
    return {"fact": _serialize_fact(fact)}


@router.patch("/facts/{fact_id}")
async def update_fact(
    fact_id: str,
    payload: FactUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    fact = (
        await db.execute(
            select(ImportantFact).where(
                ImportantFact.id == fact_id, ImportantFact.user_id == current_user.id
            )
        )
    ).scalar_one_or_none()
    if not fact:
        raise HTTPException(status_code=404, detail="Fact not found")
    if payload.text is not None:
        fact.text = payload.text.strip()
    if payload.category is not None:
        fact.category = payload.category
    if payload.status is not None:
        fact.status = payload.status
    await db.flush()
    return {"fact": _serialize_fact(fact)}


# ---------- Dedicated Decision Log ----------


@router.get("/sessions/{session_id}/decisions")
async def list_decisions(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await _require_session(db, session_id, current_user.id)
    rows = (
        await db.execute(
            select(DecisionRecord)
            .where(DecisionRecord.session_id == session_id)
            .order_by(DecisionRecord.source_timestamp, DecisionRecord.created_at)
        )
    ).scalars().all()
    return {"decisions": [_serialize_decision(d) for d in rows]}


@router.post("/sessions/{session_id}/decisions", status_code=201)
async def create_decision(
    session_id: str,
    payload: DecisionCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await _require_session(db, session_id, current_user.id)
    dec = DecisionRecord(
        session_id=session_id,
        user_id=current_user.id,
        title=payload.title.strip(),
        description=payload.description.strip(),
        speaker_label=payload.speaker_label,
        source_timestamp=payload.source_timestamp,
        source_quote=payload.source_quote or payload.description.strip(),
        status="confirmed",
    )
    db.add(dec)
    await db.flush()
    return {"decision": _serialize_decision(dec)}


@router.patch("/decisions/{decision_id}")
async def update_decision(
    decision_id: str,
    payload: DecisionUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    dec = (
        await db.execute(
            select(DecisionRecord).where(
                DecisionRecord.id == decision_id, DecisionRecord.user_id == current_user.id
            )
        )
    ).scalar_one_or_none()
    if not dec:
        raise HTTPException(status_code=404, detail="Decision not found")
    if payload.title is not None:
        dec.title = payload.title.strip()
    if payload.description is not None:
        dec.description = payload.description.strip()
    if payload.status is not None:
        dec.status = payload.status
    await db.flush()
    return {"decision": _serialize_decision(dec)}


# ---------- Real-Time Catch Me Up ----------


@router.post("/sessions/{session_id}/catch-up")
async def catch_up_session(
    session_id: str,
    payload: CatchUpRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await _require_session(db, session_id, current_user.id)
    segs = (
        await db.execute(
            select(TranscriptSegment)
            .where(TranscriptSegment.session_id == session_id)
            .order_by(TranscriptSegment.seq_index)
        )
    ).scalars().all()
    decs = (
        await db.execute(select(DecisionRecord).where(DecisionRecord.session_id == session_id))
    ).scalars().all()
    acts = (
        await db.execute(select(ActionItem).where(ActionItem.session_id == session_id))
    ).scalars().all()

    return {
        "catch_up": generate_catch_up(
            [
                {
                    "text": s.text,
                    "speaker_label": s.speaker_label,
                    "start_time": s.start_time,
                    "end_time": s.end_time,
                }
                for s in segs
            ],
            decisions=[_serialize_decision(d) for d in decs],
            action_items=[
                {"task": a.task, "assignee": a.assignee, "source_timestamp": a.source_timestamp}
                for a in acts
            ],
            window_minutes=payload.window_minutes,
            start_sec=payload.start_sec,
            end_sec=payload.end_sec,
        )
    }


# ---------- Bookmarks & Interactive Timeline ----------


@router.get("/sessions/{session_id}/bookmarks")
async def list_bookmarks(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await _require_session(db, session_id, current_user.id)
    rows = (
        await db.execute(
            select(SessionBookmark)
            .where(SessionBookmark.session_id == session_id)
            .order_by(SessionBookmark.timestamp)
        )
    ).scalars().all()
    return {
        "bookmarks": [
            {
                "id": b.id,
                "session_id": b.session_id,
                "segment_id": b.segment_id,
                "timestamp": b.timestamp,
                "title": b.title,
                "note": b.note,
                "bookmark_type": b.bookmark_type,
                "created_at": b.created_at.isoformat() if b.created_at else None,
            }
            for b in rows
        ]
    }


@router.post("/sessions/{session_id}/bookmarks", status_code=201)
async def create_bookmark(
    session_id: str,
    payload: BookmarkCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await _require_session(db, session_id, current_user.id)
    bm = SessionBookmark(
        session_id=session_id,
        user_id=current_user.id,
        segment_id=payload.segment_id,
        timestamp=payload.timestamp,
        title=payload.title.strip(),
        note=payload.note.strip(),
        bookmark_type=payload.bookmark_type,
    )
    db.add(bm)
    await db.flush()
    return {
        "bookmark": {
            "id": bm.id,
            "session_id": bm.session_id,
            "segment_id": bm.segment_id,
            "timestamp": bm.timestamp,
            "title": bm.title,
            "note": bm.note,
            "bookmark_type": bm.bookmark_type,
        }
    }


@router.delete("/bookmarks/{bookmark_id}")
async def delete_bookmark(
    bookmark_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    bm = (
        await db.execute(
            select(SessionBookmark).where(
                SessionBookmark.id == bookmark_id, SessionBookmark.user_id == current_user.id
            )
        )
    ).scalar_one_or_none()
    if not bm:
        raise HTTPException(status_code=404, detail="Bookmark not found")
    await db.delete(bm)
    await db.flush()
    return {"deleted": bookmark_id}


@router.get("/sessions/{session_id}/timeline")
async def get_interactive_timeline(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await _require_session(db, session_id, current_user.id)
    segs = (
        await db.execute(
            select(TranscriptSegment)
            .where(TranscriptSegment.session_id == session_id)
            .order_by(TranscriptSegment.seq_index)
        )
    ).scalars().all()
    bms = (
        await db.execute(
            select(SessionBookmark)
            .where(SessionBookmark.session_id == session_id)
            .order_by(SessionBookmark.timestamp)
        )
    ).scalars().all()
    decs = (
        await db.execute(
            select(DecisionRecord)
            .where(DecisionRecord.session_id == session_id)
            .order_by(DecisionRecord.source_timestamp)
        )
    ).scalars().all()
    acts = (
        await db.execute(
            select(ActionItem)
            .where(ActionItem.session_id == session_id)
            .order_by(ActionItem.source_timestamp)
        )
    ).scalars().all()

    events: list[dict] = []
    prev_lang = None
    prev_spk = None
    for s in segs:
        if s.language != prev_lang and prev_lang is not None:
            events.append(
                {
                    "type": "language_switch",
                    "timestamp": s.start_time,
                    "label": f"{prev_lang.upper()} -> {s.language.upper()}",
                    "segment_id": s.id,
                }
            )
        if s.speaker_label != prev_spk:
            events.append(
                {
                    "type": "speaker_turn",
                    "timestamp": s.start_time,
                    "label": s.speaker_label,
                    "segment_id": s.id,
                }
            )
        if s.overlapping_speech:
            events.append(
                {
                    "type": "overlap",
                    "timestamp": s.start_time,
                    "label": "Overlapping speech",
                    "segment_id": s.id,
                }
            )
        prev_lang = s.language
        prev_spk = s.speaker_label

    for b in bms:
        events.append({"type": "bookmark", "timestamp": b.timestamp, "label": b.title, "id": b.id})
    for d in decs:
        events.append({"type": "decision", "timestamp": d.source_timestamp, "label": d.title, "id": d.id})
    for a in acts:
        events.append({"type": "action_item", "timestamp": a.source_timestamp, "label": a.task, "id": a.id})

    events.sort(key=lambda e: float(e["timestamp"]))
    return {"events": events, "duration_sec": max([s.end_time for s in segs] or [0.0])}


# ---------- Transcript Correction History & Opt-In Feedback Dataset ----------


@router.get("/sessions/{session_id}/revisions")
async def list_session_revisions(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await _require_session(db, session_id, current_user.id)
    revs = (
        await db.execute(
            select(TranscriptRevision)
            .where(TranscriptRevision.session_id == session_id)
            .order_by(TranscriptRevision.created_at.desc())
        )
    ).scalars().all()
    return {
        "revisions": [
            {
                "id": r.id,
                "segment_id": r.segment_id,
                "previous_text": r.previous_text,
                "new_text": r.new_text,
                "previous_speaker": r.previous_speaker,
                "new_speaker": r.new_speaker,
                "previous_language": r.previous_language,
                "new_language": r.new_language,
                "reason": r.reason,
                "opt_in_dataset": r.opt_in_dataset,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in revs
        ],
        "retraining_notice": "Corrections are saved locally and never trigger automatic Whisper weights retraining without explicit offline fine-tuning.",
    }


@router.post("/segments/{segment_id}/revert/{revision_id}")
async def revert_segment_revision(
    segment_id: str,
    revision_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    rev = (
        await db.execute(
            select(TranscriptRevision).where(
                TranscriptRevision.id == revision_id,
                TranscriptRevision.segment_id == segment_id,
                TranscriptRevision.user_id == current_user.id,
            )
        )
    ).scalar_one_or_none()
    if not rev:
        raise HTTPException(status_code=404, detail="Revision not found")

    seg = (
        await db.execute(select(TranscriptSegment).where(TranscriptSegment.id == segment_id))
    ).scalar_one_or_none()
    if not seg:
        raise HTTPException(status_code=404, detail="Segment not found")

    # Log the revert as a new revision entry for auditability
    db.add(
        TranscriptRevision(
            segment_id=seg.id,
            session_id=seg.session_id,
            user_id=current_user.id,
            previous_text=seg.text,
            new_text=rev.previous_text,
            previous_speaker=seg.speaker_label,
            new_speaker=rev.previous_speaker,
            previous_language=seg.language,
            new_language=rev.previous_language,
            reason="reverted_revision",
            opt_in_dataset=False,
        )
    )
    seg.text = rev.previous_text
    seg.speaker_label = rev.previous_speaker
    seg.language = rev.previous_language
    await db.flush()
    return {
        "reverted": True,
        "segment_id": seg.id,
        "text": seg.text,
        "speaker_label": seg.speaker_label,
        "language": seg.language,
    }


@router.get("/feedback-dataset/export")
async def export_consented_feedback_dataset(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Export strictly user-opted-in transcript corrections as JSONL for offline evaluation/training."""
    revs = (
        await db.execute(
            select(TranscriptRevision)
            .where(
                TranscriptRevision.user_id == current_user.id,
                TranscriptRevision.opt_in_dataset.is_(True),
            )
            .order_by(TranscriptRevision.created_at)
        )
    ).scalars().all()
    lines = [
        json.dumps(
            {
                "revision_id": r.id,
                "session_id": r.session_id,
                "segment_id": r.segment_id,
                "asr_hypothesis": r.previous_text,
                "corrected_reference": r.new_text,
                "previous_language": r.previous_language,
                "corrected_language": r.new_language,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            },
            ensure_ascii=False,
        )
        for r in revs
    ]
    payload = ("\n".join(lines) + ("\n" if lines else "")).encode("utf-8")
    return Response(
        content=payload,
        media_type="application/x-ndjson",
        headers={"Content-Disposition": 'attachment; filename="speakify_optin_corrections.jsonl"'},
    )


# ---------- Intelligent Study Mode ----------


@router.post("/sessions/{session_id}/study")
async def generate_session_study_pack(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    sess = await _require_session(db, session_id, current_user.id)
    segs = (
        await db.execute(
            select(TranscriptSegment)
            .where(TranscriptSegment.session_id == session_id)
            .order_by(TranscriptSegment.seq_index)
        )
    ).scalars().all()
    study = generate_study_materials(
        sess.title,
        [
            {
                "text": s.text,
                "speaker_label": s.speaker_label,
                "start_time": s.start_time,
                "end_time": s.end_time,
            }
            for s in segs
        ],
    )
    return {"study": study}


@router.get("/sessions/{session_id}/study/export")
async def export_session_study_pack(
    session_id: str,
    fmt: Literal["md", "pdf"] = "md",
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    sess = await _require_session(db, session_id, current_user.id)
    segs = (
        await db.execute(
            select(TranscriptSegment)
            .where(TranscriptSegment.session_id == session_id)
            .order_by(TranscriptSegment.seq_index)
        )
    ).scalars().all()
    study = generate_study_materials(
        sess.title,
        [{"text": s.text, "speaker_label": s.speaker_label, "start_time": s.start_time} for s in segs],
    )
    if fmt == "pdf":
        data = export_study_pdf(study)
        media = "application/pdf"
        ext = "pdf"
    else:
        data = export_study_markdown(study)
        media = "text/markdown"
        ext = "md"
    return Response(
        content=data,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="study_{session_id[:8]}.{ext}"'},
    )


# ---------- Speaker Stats & Voice Calibration ----------


@router.get("/sessions/{session_id}/speaker-stats")
async def get_session_speaker_stats(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await _require_session(db, session_id, current_user.id)
    segs = (
        await db.execute(
            select(TranscriptSegment).where(TranscriptSegment.session_id == session_id)
        )
    ).scalars().all()
    stats = compute_speaker_stats(
        [
            {
                "speaker_label": s.speaker_label,
                "start_time": s.start_time,
                "end_time": s.end_time,
                "overlapping_speech": s.overlapping_speech,
                "language": s.language,
            }
            for s in segs
        ]
    )
    return {"speaker_stats": stats}


@router.post("/sessions/{session_id}/speakers/calibrate")
async def calibrate_session_speaker(
    session_id: str,
    file: UploadFile = File(...),
    speaker_name: str = Form(..., min_length=1, max_length=80),
    consent_confirmed: bool = Form(default=False),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Register a consented participant's reference profile cleanly without storing raw biometric voiceprints long-term."""
    if not consent_confirmed:
        raise HTTPException(
            status_code=400,
            detail="Explicit speaker consent is required before voice calibration.",
        )
    await _require_session(db, session_id, current_user.id)
    raw = await file.read()
    from app.api.audio_routes import _decode_wav_bytes

    audio, _ = _decode_wav_bytes(raw)
    processed, _ = AudioPreprocessor().process(audio, noise_suppression=True)
    emb = extract_speaker_embedding(processed, sample_rate=SAMPLE_RATE)
    if emb is None or float(np.linalg.norm(emb)) < 0.1:
        raise HTTPException(status_code=400, detail="Calibration clip needs clearer voiced speech (>= 0.5s).")

    clean_name = speaker_name.strip()
    existing = (
        await db.execute(
            select(SpeakerProfile).where(
                SpeakerProfile.session_id == session_id,
                SpeakerProfile.speaker_key == clean_name,
            )
        )
    ).scalar_one_or_none()
    if not existing:
        existing = SpeakerProfile(
            id=str(uuid.uuid4()),
            session_id=session_id,
            speaker_key=clean_name,
            display_name=clean_name,
        )
        db.add(existing)
    await db.flush()
    return {
        "calibrated": True,
        "speaker_name": clean_name,
        "embedding_dim": int(emb.size),
        "consent_confirmed": True,
    }


# ---------- Meeting Workspace & Explicit .ics Export ----------


@router.patch("/sessions/{session_id}/workspace")
async def update_session_workspace(
    session_id: str,
    payload: WorkspaceUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    sess = await _require_session(db, session_id, current_user.id)
    if payload.workspace_notes is not None:
        sess.workspace_notes = payload.workspace_notes
    if payload.agenda is not None:
        sess.agenda_json = payload.agenda
    await db.flush()
    return {
        "session_id": sess.id,
        "workspace_notes": sess.workspace_notes,
        "agenda": sess.agenda_json,
    }


@router.get("/sessions/{session_id}/export/ics")
async def export_session_ics(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    sess = await _require_session(db, session_id, current_user.id)
    acts = (
        await db.execute(select(ActionItem).where(ActionItem.session_id == session_id))
    ).scalars().all()
    decs = (
        await db.execute(select(DecisionRecord).where(DecisionRecord.session_id == session_id))
    ).scalars().all()
    ics_bytes = build_ics_calendar(
        sess.title,
        action_items=[
            {
                "id": a.id,
                "task": a.task,
                "assignee": a.assignee,
                "deadline": a.deadline,
                "source_quote": a.source_quote,
            }
            for a in acts
        ],
        decisions=[{"id": d.id, "title": d.title, "description": d.description} for d in decs],
    )
    return Response(
        content=ics_bytes,
        media_type="text/calendar",
        headers={"Content-Disposition": f'attachment; filename="speakify_{session_id[:8]}.ics"'},
    )


# ---------- RAG Retrieval Quality Evaluation ----------


@router.get("/rag/evaluate")
async def run_rag_retrieval_eval(
    current_user: User = Depends(get_current_user),  # noqa: ARG001
) -> dict:
    """Measure Recall@k and MRR@k on the bilingual Telugu-English retrieval suite."""
    return {"rag_eval": evaluate_default_bilingual_suite()}
