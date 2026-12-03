"""Conversation AI routes: summaries, action items, RAG chat, search, and vocabulary."""

from __future__ import annotations

import csv
import io
import json

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import (
    ActionItemCreateRequest,
    ActionItemUpdateRequest,
    ChatQuestionRequest,
    VocabularyCreateRequest,
)
from app.database.engine import get_db
from app.database.models import (
    ActionItem,
    MeetingSummary,
    SpeechSession,
    TranscriptSegment,
    User,
    VocabularyTerm,
)
from app.intelligence.extractor import extract_action_items_from_segments, generate_meeting_summary
from app.intelligence.rag import answer_conversation_question, semantic_retrieve
from app.services.auth import get_current_user
from app.services.security import rate_limit_expensive

router = APIRouter(prefix="/api", tags=["intelligence"])


def _serialize_action(a: ActionItem) -> dict:
    return {
        "id": a.id,
        "session_id": a.session_id,
        "task": a.task,
        "assignee": a.assignee,
        "deadline": a.deadline,
        "priority": a.priority,
        "status": a.status,
        "source_timestamp": a.source_timestamp,
        "source_quote": a.source_quote,
        "created_at": a.created_at.isoformat() if a.created_at else None,
    }


@router.post("/sessions/{session_id}/summary")
async def generate_or_refresh_summary(
    session_id: str,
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

    seg_res = await db.execute(
        select(TranscriptSegment)
        .where(TranscriptSegment.session_id == session_id)
        .order_by(TranscriptSegment.seq_index)
    )
    segs = [
        {
            "text": s.text,
            "speaker_label": s.speaker_label,
            "start_time": s.start_time,
            "end_time": s.end_time,
            "language": s.language,
        }
        for s in seg_res.scalars().all()
    ]
    data = await generate_meeting_summary(segs)

    sum_res = await db.execute(select(MeetingSummary).where(MeetingSummary.session_id == session_id))
    summary = sum_res.scalar_one_or_none()
    if summary is None:
        summary = MeetingSummary(session_id=session_id)
        db.add(summary)

    summary.overview = data["overview"]
    summary.discussion_points_json = data["discussion_points"]
    summary.decisions_json = data["decisions"]
    summary.unresolved_issues_json = data["unresolved_issues"]
    summary.questions_json = data["questions"]
    summary.follow_ups_json = data["follow_ups"]
    summary.generator_type = data["generator_type"]
    await db.flush()
    return {"summary": data}


@router.post("/sessions/{session_id}/actions/extract")
async def extract_actions_for_session(
    session_id: str,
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

    seg_res = await db.execute(
        select(TranscriptSegment)
        .where(TranscriptSegment.session_id == session_id)
        .order_by(TranscriptSegment.seq_index)
    )
    segs = [
        {"text": s.text, "speaker_label": s.speaker_label, "start_time": s.start_time}
        for s in seg_res.scalars().all()
    ]
    extracted = extract_action_items_from_segments(segs)

    existing_res = await db.execute(select(ActionItem).where(ActionItem.session_id == session_id))
    existing_tasks = {a.task.lower() for a in existing_res.scalars().all()}

    created: list[ActionItem] = []
    for item in extracted:
        if item.task.lower() in existing_tasks:
            continue
        act = ActionItem(
            session_id=session_id,
            user_id=current_user.id,
            task=item.task,
            assignee=item.assignee,
            deadline=item.deadline,
            priority=item.priority,
            status="pending_confirmation",
            source_timestamp=item.source_timestamp,
            source_quote=item.source_quote,
        )
        db.add(act)
        created.append(act)
    await db.flush()
    return {"extracted_count": len(created), "action_items": [_serialize_action(a) for a in created]}


@router.get("/actions")
async def list_actions(
    session_id: str | None = None,
    assignee: str | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    stmt = select(ActionItem).where(ActionItem.user_id == current_user.id)
    if session_id:
        stmt = stmt.where(ActionItem.session_id == session_id)
    stmt = stmt.order_by(ActionItem.created_at.desc())
    items = (await db.execute(stmt)).scalars().all()

    if assignee:
        items = [a for a in items if assignee.lower() in a.assignee.lower()]
    if status_filter:
        items = [a for a in items if a.status == status_filter]
    return {"action_items": [_serialize_action(a) for a in items]}


@router.post("/actions", status_code=status.HTTP_201_CREATED)
async def create_action(
    payload: ActionItemCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    s_res = await db.execute(
        select(SpeechSession).where(
            SpeechSession.id == payload.session_id, SpeechSession.user_id == current_user.id
        )
    )
    if not s_res.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Session not found")

    item = ActionItem(
        session_id=payload.session_id,
        user_id=current_user.id,
        task=payload.task.strip(),
        assignee=payload.assignee.strip() or "Unspecified",
        deadline=payload.deadline.strip() or "Unspecified",
        priority=payload.priority,
        status="pending_confirmation",
    )
    db.add(item)
    await db.flush()
    return {"action_item": _serialize_action(item)}


@router.patch("/actions/{action_id}")
async def update_action(
    action_id: str,
    payload: ActionItemUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    res = await db.execute(
        select(ActionItem).where(ActionItem.id == action_id, ActionItem.user_id == current_user.id)
    )
    item = res.scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail="Action item not found")
    if payload.task is not None:
        item.task = payload.task.strip()
    if payload.assignee is not None:
        item.assignee = payload.assignee.strip() or "Unspecified"
    if payload.deadline is not None:
        item.deadline = payload.deadline.strip() or "Unspecified"
    if payload.priority is not None:
        item.priority = payload.priority
    if payload.status is not None:
        item.status = payload.status
    await db.flush()
    return {"action_item": _serialize_action(item)}


@router.delete("/actions/{action_id}")
async def delete_action(
    action_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    res = await db.execute(
        select(ActionItem).where(ActionItem.id == action_id, ActionItem.user_id == current_user.id)
    )
    item = res.scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail="Action item not found")
    await db.delete(item)
    await db.flush()
    return {"deleted": action_id}


@router.get("/actions/export")
async def export_actions(
    fmt: str = Query(default="csv"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    res = await db.execute(
        select(ActionItem)
        .where(ActionItem.user_id == current_user.id)
        .order_by(ActionItem.created_at.desc())
    )
    items = [_serialize_action(a) for a in res.scalars().all()]
    if fmt == "json":
        return Response(
            content=json.dumps({"action_items": items}, indent=2).encode("utf-8"),
            media_type="application/json",
            headers={"Content-Disposition": 'attachment; filename="speakify_action_items.json"'},
        )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "session_id", "task", "assignee", "deadline", "priority", "status", "source_timestamp", "source_quote"])
    for a in items:
        writer.writerow([a["id"], a["session_id"], a["task"], a["assignee"], a["deadline"], a["priority"], a["status"], a["source_timestamp"], a["source_quote"]])
    return Response(
        content=buf.getvalue().encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="speakify_action_items.csv"'},
    )


async def _load_user_transcript_records(
    db: AsyncSession, user_id: str, session_id: str | None = None
) -> list[dict]:
    stmt = (
        select(TranscriptSegment, SpeechSession.title, SpeechSession.created_at)
        .join(SpeechSession, TranscriptSegment.session_id == SpeechSession.id)
        .where(SpeechSession.user_id == user_id)
    )
    if session_id:
        stmt = stmt.where(SpeechSession.id == session_id)
    stmt = stmt.order_by(SpeechSession.created_at.desc(), TranscriptSegment.seq_index)
    rows = (await db.execute(stmt)).all()
    return [
        {
            "id": seg.id,
            "session_id": seg.session_id,
            "session_title": title,
            "session_created_at": created_at.isoformat() if created_at else "",
            "speaker_label": seg.speaker_label,
            "start_time": seg.start_time,
            "end_time": seg.end_time,
            "language": seg.language,
            "text": seg.text,
            "confidence": seg.confidence,
        }
        for seg, title, created_at in rows
    ]


@router.post("/chat", dependencies=[Depends(rate_limit_expensive)])
async def chat_with_conversations(
    payload: ChatQuestionRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    records = await _load_user_transcript_records(db, current_user.id, payload.session_id)
    result = await answer_conversation_question(
        payload.question,
        records,
        speaker_filter=payload.speaker_filter,
    )
    return result


@router.get("/search")
async def search_transcripts(
    q: str = Query(default=""),
    mode: str = Query(default="hybrid"),  # keyword | semantic | hybrid
    speaker: str | None = None,
    language: str | None = None,
    min_time: float | None = None,
    max_time: float | None = None,
    session_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    records = await _load_user_transcript_records(db, current_user.id, session_id)

    filtered = []
    for r in records:
        if speaker and speaker.lower() not in r["speaker_label"].lower():
            continue
        if language and language != "all" and r["language"] != language:
            continue
        if min_time is not None and r["start_time"] < min_time:
            continue
        if max_time is not None and r["end_time"] > max_time:
            continue
        filtered.append(r)

    if not q.strip():
        return {"results": filtered[:50], "mode": "filter", "total": len(filtered)}

    q_low = q.strip().lower()
    keyword_hits = [r for r in filtered if q_low in r["text"].lower()]

    if mode == "keyword":
        return {"results": keyword_hits[:40], "mode": "keyword", "total": len(keyword_hits)}

    sem_chunks, embed_backend = semantic_retrieve(q, filtered, top_k=20)
    sem_ids = {c.segment_id: c.score for c in sem_chunks}

    merged: list[dict] = []
    seen: set[str] = set()
    for r in keyword_hits:
        item = {**r, "score": round(max(0.85, sem_ids.get(r["id"], 0.85)), 4)}
        merged.append(item)
        seen.add(r["id"])
    for c in sem_chunks:
        if c.segment_id not in seen:
            orig = next((r for r in filtered if r["id"] == c.segment_id), None)
            if orig:
                merged.append({**orig, "score": c.score})
                seen.add(c.segment_id)

    return {"results": merged[:40], "mode": mode, "embedding_backend": embed_backend, "total": len(merged)}


@router.get("/vocabulary")
async def list_vocabulary(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    res = await db.execute(
        select(VocabularyTerm)
        .where(VocabularyTerm.user_id == current_user.id)
        .order_by(VocabularyTerm.created_at.desc())
    )
    terms = res.scalars().all()
    return {
        "terms": [
            {
                "id": t.id,
                "term": t.term,
                "category": t.category,
                "language": t.language,
                "phonetic_hint": t.phonetic_hint,
                "created_at": t.created_at.isoformat() if t.created_at else None,
            }
            for t in terms
        ]
    }


@router.post("/vocabulary", status_code=status.HTTP_201_CREATED)
async def add_vocabulary_term(
    payload: VocabularyCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    term = VocabularyTerm(
        user_id=current_user.id,
        term=payload.term.strip(),
        category=payload.category,
        language=payload.language,
        phonetic_hint=payload.phonetic_hint,
    )
    db.add(term)
    await db.flush()
    return {
        "term": {
            "id": term.id,
            "term": term.term,
            "category": term.category,
            "language": term.language,
            "phonetic_hint": term.phonetic_hint,
            "created_at": term.created_at.isoformat() if term.created_at else None,
        }
    }


@router.delete("/vocabulary/{term_id}")
async def delete_vocabulary_term(
    term_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    res = await db.execute(
        select(VocabularyTerm).where(
            VocabularyTerm.id == term_id, VocabularyTerm.user_id == current_user.id
        )
    )
    term = res.scalar_one_or_none()
    if not term:
        raise HTTPException(status_code=404, detail="Vocabulary term not found")
    await db.delete(term)
    await db.flush()
    return {"deleted": term_id}
