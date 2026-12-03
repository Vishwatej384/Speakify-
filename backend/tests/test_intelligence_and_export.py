"""Tests for action item extraction, summaries, RAG retrieval, and 6-format exports."""

from __future__ import annotations

import json

import pytest

from app.intelligence.extractor import extract_action_items_from_segments, generate_meeting_summary
from app.intelligence.rag import answer_conversation_question
from app.services.exporter import export_session


def test_action_item_extraction_never_invents_fields() -> None:
    segs = [
        {
            "text": "Tejas, complete the backend by Thursday evening.",
            "speaker_label": "Speaker 1",
            "start_time": 12.0,
        },
        {
            "text": "Yes, we should fix the login bug.",
            "speaker_label": "Speaker 2",
            "start_time": 25.0,
        },
    ]
    items = extract_action_items_from_segments(segs)
    assert len(items) == 2
    assert items[0].assignee == "Tejas"
    assert "Thursday evening" in items[0].deadline
    # Second sentence starts with "Yes," and omits assignee/deadline -> must remain Unspecified
    assert items[1].assignee == "Unspecified"
    assert items[1].deadline == "Unspecified"


@pytest.mark.asyncio
async def test_summary_and_rag_grounding() -> None:
    segs = [
        {"id": "1", "session_id": "s1", "session_title": "Sync", "text": "Yes, we confirmed adaptive noise suppression stays enabled locally.", "speaker_label": "Priya", "start_time": 5.0, "end_time": 9.0, "language": "en"},
        {"id": "2", "session_id": "s1", "session_title": "Sync", "text": "Can we deploy tomorrow?", "speaker_label": "Tejas", "start_time": 10.0, "end_time": 13.0, "language": "en"},
    ]
    summary = await generate_meeting_summary(segs)
    assert len(summary["decisions"]) == 1
    assert len(summary["questions"]) == 1

    rag_hit = await answer_conversation_question("What decisions were made?", segs)
    assert rag_hit["grounded"] is True
    assert len(rag_hit["citations"]) >= 1

    rag_miss = await answer_conversation_question("What is the secret nuclear launch code?", segs)
    assert rag_miss["grounded"] is False


@pytest.mark.asyncio
async def test_multilingual_telugu_english_rag_retrieval() -> None:
    segs = [
        {
            "id": "0",
            "session_id": "s1",
            "session_title": "Telugu-English Sync",
            "text": "Good afternoon everyone. Let us review the sprint.",
            "speaker_label": "Speaker 1",
            "start_time": 0.0,
            "end_time": 4.0,
            "language": "en",
        },
        {
            "id": "1",
            "session_id": "s1",
            "session_title": "Telugu-English Sync",
            "text": "The demo is on Friday. వీడియో నేను గురువారం సాయంత్రానికి పంపిస్తాను.",
            "speaker_label": "Speaker 2",
            "start_time": 5.0,
            "end_time": 11.0,
            "language": "te",
        },
        {
            "id": "2",
            "session_id": "s1",
            "session_title": "Telugu-English Sync",
            "text": "Tejas, complete the backend API before 5 PM.",
            "speaker_label": "Speaker 3",
            "start_time": 12.0,
            "end_time": 16.0,
            "language": "en",
        },
    ]
    en_to_te = await answer_conversation_question("When will the video be sent?", segs)
    assert en_to_te["grounded"] is True
    assert en_to_te["citations"][0]["segment_id"] == "1"

    te_to_te = await answer_conversation_question("వీడియో ఎప్పుడు పంపిస్తారు?", segs)
    assert te_to_te["grounded"] is True
    assert te_to_te["citations"][0]["segment_id"] == "1"


def test_export_all_six_formats() -> None:
    meta = {"title": "Test Meeting", "created_at": "2026-12-03", "inference_mode": "adaptive"}
    segs = [
        {
            "seq_index": 0,
            "start_time": 0.0,
            "end_time": 3.5,
            "speaker_label": "Speaker 1",
            "language": "te",
            "code_switched": True,
            "confidence": 0.9,
            "text": "The demo is on Friday. వీడియో పంపిస్తాను.",
            "translated_text": "The demo is on Friday. I will send the video.",
            "translation_language": "en",
            "overlapping_speech": False,
        }
    ]
    for fmt in ("txt", "csv", "json", "pdf", "srt", "vtt"):
        raw, mime, ext = export_session(
            session_meta=meta,
            segments=segs,
            action_items=[],
            summary={"overview": "Short test summary"},
            fmt=fmt,  # type: ignore[arg-type]
        )
        assert ext == fmt
        assert len(raw) > 20
        if fmt == "json":
            parsed = json.loads(raw.decode("utf-8"))
            assert parsed["segments"][0]["speaker_label"] == "Speaker 1"
        if fmt == "pdf":
            assert raw.startswith(b"%PDF")
        if fmt == "vtt":
            assert b"WEBVTT" in raw
