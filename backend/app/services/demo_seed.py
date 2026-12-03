"""Clearly labeled Demonstration Mode sample session seeder."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import (
    ActionItem,
    MeetingSummary,
    SpeakerProfile,
    SpeechSession,
    TranscriptSegment,
)
from app.intelligence.extractor import extract_action_items_from_segments
from app.speech.language_utils import extract_critical_entities

DEMO_SEGMENTS = [
    {
        "seq_index": 0,
        "start_time": 0.0,
        "end_time": 6.4,
        "text": "Good afternoon everyone. Let's review the Telugu-English captioning sprint for Friday's campus demo.",
        "language": "en",
        "code_switched": False,
        "speaker_label": "Speaker 1",
        "confidence": 0.94,
        "snr_db": 21.5,
        "translated_text": "అందరికీ శుభ మధ్యాహ్నం. శుక్రవారం క్యాంపస్ డెమో కోసం తెలుగు-ఇంగ్లీష్ క్యాప్షనింగ్ స్ప్రింట్‌ను సమీక్షిద్దాం.",
        "translation_language": "te",
    },
    {
        "seq_index": 1,
        "start_time": 6.6,
        "end_time": 13.8,
        "text": "The demo is on Friday. వీడియో నేను గురువారం సాయంత్రానికి పంపిస్తాను.",
        "language": "te",
        "code_switched": True,
        "speaker_label": "Speaker 2",
        "confidence": 0.89,
        "snr_db": 18.2,
        "translated_text": "The demo is on Friday. I will send the video by Thursday evening.",
        "translation_language": "en",
    },
    {
        "seq_index": 2,
        "start_time": 14.0,
        "end_time": 21.2,
        "text": "Tejas, complete the backend by Thursday evening. Also verify the 8000 port WebSocket queue limit.",
        "language": "en",
        "code_switched": False,
        "speaker_label": "Speaker 1",
        "confidence": 0.91,
        "snr_db": 20.1,
        "translated_text": "తేజస్, గురువారం సాయంత్రం లోపు బ్యాకెండ్ పూర్తి చేయండి. అలాగే 8000 పోర్ట్ WebSocket క్యూ పరిమితిని ధృవీకరించండి.",
        "translation_language": "te",
    },
    {
        "seq_index": 3,
        "start_time": 21.5,
        "end_time": 28.0,
        "text": "Priya, please share the accessibility testing checklist before 5:00 PM tomorrow. Are we keeping noise suppression enabled by default?",
        "language": "en",
        "code_switched": False,
        "speaker_label": "Speaker 3",
        "confidence": 0.88,
        "snr_db": 16.4,
        "translated_text": None,
        "translation_language": None,
    },
    {
        "seq_index": 4,
        "start_time": 28.2,
        "end_time": 34.5,
        "text": "Yes, we confirmed adaptive noise suppression stays enabled by default, and we still need to test noisy classroom fan audio.",
        "language": "en",
        "code_switched": False,
        "speaker_label": "Speaker 1",
        "confidence": 0.76,
        "snr_db": 11.2,
        "overlapping_speech": True,
        "speaker_uncertain": True,
        "translated_text": None,
        "translation_language": None,
    },
]


async def create_demo_session(db: AsyncSession, user_id: str) -> SpeechSession:
    """Create a clearly marked [DEMO SAMPLE] session for product walkthroughs."""
    session = SpeechSession(
        user_id=user_id,
        title="[DEMO SAMPLE] Campus Sprint & Telugu-English Standup",
        source_type="demo",
        status="completed",
        inference_mode="adaptive",
        language_mode="auto",
        translation_target="te",
        noise_suppression=True,
        diarization_enabled=True,
        recording_consent=False,
        is_demo=True,
        duration_sec=34.5,
        avg_latency_ms=342.0,
        asr_backend_used="demo-sample",
        asr_model_used="sample-fixture",
    )
    db.add(session)
    await db.flush()

    for spk_key, name, color in [
        ("Speaker 1", "Speaker 1 (Host)", "#8B5CF6"),
        ("Speaker 2", "Speaker 2 (Priya)", "#06B6D4"),
        ("Speaker 3", "Speaker 3 (Tejas)", "#10B981"),
    ]:
        db.add(
            SpeakerProfile(
                session_id=session.id,
                speaker_key=spk_key,
                display_name=name,
                color_hex=color,
            )
        )

    seg_dicts: list[dict] = []
    for item in DEMO_SEGMENTS:
        entities = extract_critical_entities(item["text"], None, item["confidence"])
        seg = TranscriptSegment(
            session_id=session.id,
            seq_index=item["seq_index"],
            start_time=item["start_time"],
            end_time=item["end_time"],
            text=item["text"],
            original_text=item["text"],
            translated_text=item.get("translated_text"),
            translation_language=item.get("translation_language"),
            language=item["language"],
            language_confidence=0.92,
            code_switched=item["code_switched"],
            speaker_label=item["speaker_label"],
            speaker_uncertain=bool(item.get("speaker_uncertain", False)),
            overlapping_speech=bool(item.get("overlapping_speech", False)),
            confidence=item["confidence"],
            is_final=True,
            entities_json=entities,
            inference_mode="adaptive",
            inference_ms=340.0,
            snr_db=item["snr_db"],
        )
        db.add(seg)
        seg_dicts.append(item)

    extracted = extract_action_items_from_segments(seg_dicts)
    for act in extracted:
        db.add(
            ActionItem(
                session_id=session.id,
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

    db.add(
        MeetingSummary(
            session_id=session.id,
            overview="[DEMO SAMPLE] Sprint planning covering Friday's Telugu-English demo, backend WebSocket queue limits, and accessibility testing.",
            discussion_points_json=[
                {"text": "Campus demo scheduled for Friday with Telugu-English code-switched live captions.", "timestamp_label": "00:00"},
                {"text": "Speaker 2 committed to sending the demo video by Thursday evening.", "timestamp_label": "00:06"},
            ],
            decisions_json=[
                {"text": "Adaptive noise suppression remains enabled by default.", "timestamp_label": "00:28"},
            ],
            unresolved_issues_json=[
                {"text": "Noisy classroom fan audio validation still pending.", "timestamp_label": "00:28"},
            ],
            questions_json=[
                {"text": "Are we keeping noise suppression enabled by default?", "timestamp_label": "00:21"},
            ],
            follow_ups_json=[
                {"text": "Tejas to complete backend & port 8000 WebSocket check by Thursday evening.", "timestamp_label": "00:14"},
                {"text": "Priya to share accessibility testing checklist before 5:00 PM tomorrow.", "timestamp_label": "00:21"},
            ],
            generator_type="demo-sample",
        )
    )
    await db.flush()
    return session
