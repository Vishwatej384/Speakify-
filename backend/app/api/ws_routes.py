"""WebSocket gateways for live microphone streaming and multi-device caption rooms."""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid

import numpy as np
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from app.audio.buffer import AudioChunk, BoundedAudioQueue, ConsentedWavWriter
from app.audio.preprocessing import SAMPLE_RATE, AudioPreprocessor
from app.config import get_settings
from app.database.engine import get_session_factory
from app.database.models import (
    DecisionRecord,
    ImportantFact,
    SpeechSession,
    TranscriptSegment,
    VocabularyTerm,
)
from app.diarization.diarizer import OnlineSpeakerDiarizer
from app.intelligence.study_and_catchup import extract_live_facts_and_decisions
from app.services.auth import decode_access_token
from app.services.rooms import get_room_manager
from app.services.security import ws_ticket_store
from app.speech.adaptive_engine import AdaptiveInferenceEngine, EmittedCaption
from app.speech.transcriber import get_shared_whisper_engine
from app.translation.translator import get_translator

logger = logging.getLogger(__name__)

router = APIRouter(tags=["websockets"])


def _validate_ws_origin(websocket: WebSocket) -> bool:
    origin = websocket.headers.get("origin")
    if not origin:
        return True
    allowed = set(get_settings().cors_origin_list)
    allowed.update({"http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:8000", "http://127.0.0.1:8000"})
    return origin in allowed


@router.websocket("/ws/transcribe/{session_id}")
async def live_transcribe_ws(websocket: WebSocket, session_id: str) -> None:
    """Bidirectional live audio streaming -> adaptive ASR -> diarization -> translation -> DB & Room."""
    if not _validate_ws_origin(websocket):
        await websocket.close(code=1008, reason="Origin not allowed")
        return

    ticket = websocket.query_params.get("ticket")
    token = websocket.query_params.get("token")
    user_id = ""
    if ticket:
        ticket_meta = ws_ticket_store.consume(ticket, scope="transcribe", resource_id=session_id)
        if not ticket_meta:
            await websocket.close(code=1008, reason="Invalid or expired WebSocket ticket")
            return
        user_id = str(ticket_meta.get("user_id", ""))
    elif token:
        logger.debug("WebSocket session=%s using legacy ?token= query authentication", session_id)
        try:
            payload = decode_access_token(token)
            user_id = str(payload.get("sub", ""))
        except Exception:
            await websocket.close(code=1008, reason="Invalid token")
            return
    else:
        await websocket.close(code=1008, reason="WebSocket ticket or token required")
        return

    factory = get_session_factory()
    async with factory() as db:
        res = await db.execute(
            select(SpeechSession).where(
                SpeechSession.id == session_id, SpeechSession.user_id == user_id
            )
        )
        session = res.scalar_one_or_none()
        if not session:
            await websocket.close(code=1008, reason="Session not found")
            return

        vocab_res = await db.execute(
            select(VocabularyTerm.term).where(VocabularyTerm.user_id == user_id)
        )
        vocab_terms = [r[0] for r in vocab_res.all()]
        vocab_prompt = ", ".join(vocab_terms[:40]) if vocab_terms else None

        existing_count_res = await db.execute(
            select(TranscriptSegment.id).where(TranscriptSegment.session_id == session_id)
        )
        seq_counter = len(existing_count_res.all())

        session.status = "live"
        await db.commit()

        session_cfg = {
            "mode": session.inference_mode,
            "language": session.language_mode,
            "constraint_mode": getattr(session, "language_constraint_mode", "single"),
            "expected_languages": getattr(session, "expected_languages_json", None) or [session.primary_language if hasattr(session, "primary_language") else "en"],
            "primary_language": getattr(session, "primary_language", "en"),
            "expected_speaker_count": getattr(session, "expected_speaker_count", None),
            "translation_target": session.translation_target,
            "noise_suppression": session.noise_suppression,
            "diarization_enabled": session.diarization_enabled,
            "recording_consent": session.recording_consent,
            "recording_path": session.recording_path,
            "room_code": session.room_code,
        }

    await websocket.accept()

    settings = get_settings()
    audio_queue = BoundedAudioQueue(maxsize=settings.max_audio_queue_chunks)
    preprocessor = AudioPreprocessor(vad_threshold=settings.vad_threshold)
    whisper = get_shared_whisper_engine()
    adaptive = AdaptiveInferenceEngine(
        whisper,
        preprocessor,
        mode=session_cfg["mode"],  # type: ignore[arg-type]
        language=session_cfg["language"],
        constraint_mode=session_cfg["constraint_mode"],
        expected_languages=session_cfg["expected_languages"],
        primary_language=session_cfg["primary_language"],
        noise_suppression=session_cfg["noise_suppression"],
        vocabulary_prompt=vocab_prompt,
    )
    diarizer = OnlineSpeakerDiarizer(max_speakers=session_cfg.get("expected_speaker_count") or 8)
    translator = get_translator()
    room_mgr = get_room_manager()

    wav_writer: ConsentedWavWriter | None = None
    if session_cfg["recording_consent"] and session_cfg["recording_path"]:
        from pathlib import Path

        wav_writer = ConsentedWavWriter(Path(session_cfg["recording_path"]))

    paused = False
    timeline_sec = 0.0
    latencies: list[float] = []
    bg_tasks: set[asyncio.Task] = set()

    async def send_safe(msg: dict) -> None:
        try:
            await websocket.send_json(msg)
        except Exception:
            pass

    async def translate_and_update(seg_id: str, text: str, src_lang: str, tgt_lang: str, code_switched: bool) -> None:
        tr = await translator.translate(
            text, source_lang=src_lang, target_lang=tgt_lang, code_switched=code_switched
        )
        async with factory() as db_tr:
            seg_r = await db_tr.execute(
                select(TranscriptSegment).where(TranscriptSegment.id == seg_id)
            )
            seg_obj = seg_r.scalar_one_or_none()
            if seg_obj:
                seg_obj.translated_text = tr.translated_text
                seg_obj.translation_language = tgt_lang
                seg_obj.translation_uncertain = tr.uncertain
                seg_obj.translation_note = tr.note
                await db_tr.commit()

        update_msg = {
            "type": "translation_update",
            "segment_id": seg_id,
            "translated_text": tr.translated_text,
            "translation_language": tgt_lang,
            "translation_uncertain": tr.uncertain,
            "translation_note": tr.note,
            "backend_used": tr.backend_used,
        }
        await send_safe(update_msg)
        if session_cfg["room_code"]:
            await room_mgr.broadcast(session_cfg["room_code"], update_msg)

    async def persist_and_emit(cap: EmittedCaption) -> None:
        nonlocal seq_counter
        if not cap.is_final:
            partial_payload = {
                "type": "caption",
                "is_final": False,
                "start_time": round(cap.start_time, 2),
                "end_time": round(cap.end_time, 2),
                "text": cap.text,
                "language": cap.language,
                "code_switched": cap.code_switched,
                "unexpected_script": cap.unexpected_script,
                "unexpected_scripts_found": cap.unexpected_scripts_found,
                "confidence": cap.confidence,
                "inference_mode": cap.inference_mode,
                "preprocessing_ms": cap.preprocessing_ms,
                "inference_ms": cap.inference_ms,
                "e2e_latency_ms": cap.e2e_latency_ms,
                "overlapping_speech": cap.overlapping_speech,
            }
            await send_safe(partial_payload)
            if session_cfg["room_code"]:
                await room_mgr.broadcast(session_cfg["room_code"], partial_payload)
            return

        attrib = diarizer.assign_speaker(
            cap.audio_segment,
            overlapping_speech=cap.overlapping_speech,
            enabled=bool(session_cfg["diarization_enabled"]),
        )

        seg_id = str(uuid.uuid4())
        seq_idx = seq_counter
        seq_counter += 1
        latencies.append(cap.inference_ms)

        async with factory() as db_seg:
            db_seg.add(
                TranscriptSegment(
                    id=seg_id,
                    session_id=session_id,
                    seq_index=seq_idx,
                    start_time=round(cap.start_time, 2),
                    end_time=round(cap.end_time, 2),
                    text=cap.text,
                    original_text=cap.text,
                    language=cap.language,
                    language_confidence=cap.language_confidence,
                    language_uncertain=cap.language_uncertain,
                    code_switched=cap.code_switched,
                    unexpected_script=cap.unexpected_script,
                    unexpected_scripts_json=cap.unexpected_scripts_found,
                    speaker_label=attrib.speaker_label,
                    speaker_uncertain=attrib.speaker_uncertain,
                    overlapping_speech=cap.overlapping_speech,
                    confidence=cap.confidence,
                    is_final=True,
                    entities_json=cap.entities,
                    words_json=cap.words,
                    inference_mode=cap.inference_mode,
                    preprocessing_ms=cap.preprocessing_ms,
                    inference_ms=cap.inference_ms,
                    e2e_latency_ms=cap.e2e_latency_ms,
                    snr_db=cap.snr_db,
                )
            )
            await db_seg.commit()

        final_payload = {
            "type": "caption",
            "id": seg_id,
            "seq_index": seq_idx,
            "is_final": True,
            "start_time": round(cap.start_time, 2),
            "end_time": round(cap.end_time, 2),
            "text": cap.text,
            "language": cap.language,
            "language_confidence": cap.language_confidence,
            "language_uncertain": cap.language_uncertain,
            "code_switched": cap.code_switched,
            "unexpected_script": cap.unexpected_script,
            "unexpected_scripts_found": cap.unexpected_scripts_found,
            "speaker_label": attrib.speaker_label,
            "speaker_uncertain": attrib.speaker_uncertain,
            "speaker_color": attrib.color_hex,
            "overlapping_speech": cap.overlapping_speech,
            "confidence": cap.confidence,
            "entities": cap.entities,
            "words": cap.words,
            "inference_mode": cap.inference_mode,
            "preprocessing_ms": cap.preprocessing_ms,
            "inference_ms": cap.inference_ms,
            "e2e_latency_ms": cap.e2e_latency_ms,
            "snr_db": cap.snr_db,
            "reprocessed": cap.reprocessed,
        }
        await send_safe(final_payload)
        if session_cfg["room_code"]:
            await room_mgr.broadcast(session_cfg["room_code"], final_payload)

        tgt_lang = session_cfg["translation_target"]
        if tgt_lang:
            t = asyncio.create_task(
                translate_and_update(seg_id, cap.text, cap.language, tgt_lang, cap.code_switched)
            )
            bg_tasks.add(t)
            t.add_done_callback(bg_tasks.discard)

        # Non-blocking live important-fact & decision extraction
        live_facts, live_decisions = extract_live_facts_and_decisions(
            cap.text, start_time=round(cap.start_time, 2), speaker_label=attrib.speaker_label
        )
        if live_facts or live_decisions:
            async def _persist_live_intel() -> None:
                async with factory() as db_int:
                    fact_payloads: list[dict] = []
                    dec_payloads: list[dict] = []
                    for lf in live_facts:
                        fid = str(uuid.uuid4())
                        db_int.add(
                            ImportantFact(
                                id=fid,
                                session_id=session_id,
                                user_id=user_id,
                                category=lf["category"],
                                text=lf["text"],
                                speaker_label=lf["speaker_label"],
                                source_timestamp=lf["source_timestamp"],
                                source_quote=lf["source_quote"],
                                status="pending",
                            )
                        )
                        fact_payloads.append({"id": fid, **lf, "status": "pending"})
                    for ld in live_decisions:
                        did = str(uuid.uuid4())
                        db_int.add(
                            DecisionRecord(
                                id=did,
                                session_id=session_id,
                                user_id=user_id,
                                title=ld["title"],
                                description=ld["description"],
                                speaker_label=ld["speaker_label"],
                                source_timestamp=ld["source_timestamp"],
                                source_quote=ld["source_quote"],
                                status="pending",
                            )
                        )
                        dec_payloads.append({"id": did, **ld, "status": "pending"})
                    await db_int.commit()
                for fp in fact_payloads:
                    await send_safe({"type": "live_fact", "fact": fp})
                for dp in dec_payloads:
                    await send_safe({"type": "live_decision", "decision": dp})

            t_int = asyncio.create_task(_persist_live_intel())
            bg_tasks.add(t_int)
            t_int.add_done_callback(bg_tasks.discard)

    async def inference_worker() -> None:
        try:
            while True:
                chunk = await audio_queue.get()
                if chunk is None:
                    break
                emitted, metrics, telemetry = await adaptive.process_chunk(
                    chunk.samples,
                    chunk.start_time,
                    chunk.end_time,
                    queue_depth=audio_queue.depth,
                    chunk_received_monotonic=chunk.received_monotonic,
                )
                await send_safe(
                    {
                        "type": "telemetry",
                        "audio": metrics.to_dict(),
                        "engine": telemetry.to_dict(),
                        "queue": audio_queue.stats(),
                    }
                )
                for cap in emitted:
                    await persist_and_emit(cap)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception("Inference worker error: %s", exc)
            await send_safe({"type": "error", "message": f"Speech inference error: {exc}"})

    worker_task = asyncio.create_task(inference_worker())

    await send_safe(
        {
            "type": "ready",
            "session_id": session_id,
            "backend": whisper.backend,
            "model": whisper.model_size,
            "silero_vad": preprocessor.vad.is_silero_active,
        }
    )

    try:
        while True:
            msg = await websocket.receive()
            if msg["type"] == "websocket.disconnect":
                break

            if "bytes" in msg and msg["bytes"] is not None:
                if paused:
                    continue
                raw = msg["bytes"]
                if len(raw) % 2 != 0:
                    raw = raw[:-1]
                if not raw:
                    continue
                pcm16 = np.frombuffer(raw, dtype=np.int16)
                samples = (pcm16.astype(np.float32) / 32768.0).clip(-1.0, 1.0)
                if wav_writer is not None:
                    wav_writer.write(samples)
                dur = len(samples) / SAMPLE_RATE
                chunk = AudioChunk(
                    samples=samples,
                    start_time=timeline_sec,
                    end_time=timeline_sec + dur,
                    received_monotonic=time.monotonic(),
                )
                timeline_sec += dur
                pushed = audio_queue.push_nowait(chunk)
                if not pushed or audio_queue.is_delayed:
                    await send_safe(
                        {
                            "type": "status",
                            "status": "delayed_processing",
                            "queue_depth": audio_queue.depth,
                            "dropped_chunks": audio_queue.dropped_chunks,
                            "dropped_samples": audio_queue.dropped_samples,
                        }
                    )

            elif "text" in msg and msg["text"] is not None:
                try:
                    cmd = json.loads(msg["text"])
                except json.JSONDecodeError:
                    continue
                action = cmd.get("type")
                if action == "pause":
                    paused = True
                    tail = await adaptive.flush(timeline_sec)
                    if tail:
                        await persist_and_emit(tail)
                    await send_safe({"type": "status", "status": "paused"})
                elif action == "resume":
                    paused = False
                    await send_safe({"type": "status", "status": "live"})
                elif action == "config":
                    if "mode" in cmd:
                        adaptive.set_mode(cmd["mode"])
                        session_cfg["mode"] = cmd["mode"]
                    if any(
                        k in cmd
                        for k in ("language", "constraint_mode", "expected_languages", "primary_language")
                    ):
                        adaptive.update_language_policy(
                            language=cmd.get("language"),
                            constraint_mode=cmd.get("constraint_mode"),
                            expected_languages=cmd.get("expected_languages"),
                            primary_language=cmd.get("primary_language"),
                        )
                        if "language" in cmd:
                            session_cfg["language"] = cmd["language"]
                        if "constraint_mode" in cmd:
                            session_cfg["constraint_mode"] = cmd["constraint_mode"]
                        if "expected_languages" in cmd:
                            session_cfg["expected_languages"] = cmd["expected_languages"]
                        if "primary_language" in cmd:
                            session_cfg["primary_language"] = cmd["primary_language"]
                    if "noise_suppression" in cmd:
                        adaptive.noise_suppression = bool(cmd["noise_suppression"])
                        session_cfg["noise_suppression"] = bool(cmd["noise_suppression"])
                    if cmd.get("preprocess_mode") in ("raw", "standard", "noisy"):
                        adaptive.set_preprocess_mode(cmd["preprocess_mode"])
                        session_cfg["preprocess_mode"] = cmd["preprocess_mode"]
                    if "translation_target" in cmd:
                        session_cfg["translation_target"] = cmd["translation_target"] or None
                    if "diarization_enabled" in cmd:
                        session_cfg["diarization_enabled"] = bool(cmd["diarization_enabled"])
                    await send_safe({"type": "config_ack", "config": session_cfg})
                elif action == "stop":
                    break
    except WebSocketDisconnect:
        pass
    finally:
        await audio_queue.close()
        try:
            await asyncio.wait_for(worker_task, timeout=10.0)
        except Exception:
            worker_task.cancel()

        tail = await adaptive.flush(timeline_sec)
        if tail:
            await persist_and_emit(tail)

        if bg_tasks:
            await asyncio.gather(*bg_tasks, return_exceptions=True)

        if wav_writer is not None:
            wav_writer.close()

        async with factory() as db_end:
            res = await db_end.execute(select(SpeechSession).where(SpeechSession.id == session_id))
            sess = res.scalar_one_or_none()
            if sess:
                sess.status = "completed"
                sess.duration_sec = round(timeline_sec, 2)
                sess.avg_latency_ms = round(sum(latencies) / len(latencies), 1) if latencies else 0.0
                sess.asr_backend_used = whisper.backend
                sess.asr_model_used = whisper.model_size
                await db_end.commit()


@router.websocket("/ws/rooms/{room_code}")
async def live_room_ws(websocket: WebSocket, room_code: str) -> None:
    """Multi-device Live Room WebSocket with independent per-participant translation."""
    if not _validate_ws_origin(websocket):
        await websocket.close(code=1008, reason="Origin not allowed")
        return

    mgr = get_room_manager()
    room = mgr.get_room(room_code)
    if not room:
        await websocket.close(code=1008, reason="Room not found or expired")
        return

    display_name = websocket.query_params.get("name", "Participant")[:40]
    role = websocket.query_params.get("role", "readonly")
    if role not in ("host", "participant", "readonly"):
        role = "readonly"
    if role == "host":
        # Verify caller owns this room before granting host role (ticket preferred, JWT fallback)
        ticket = websocket.query_params.get("ticket")
        token = websocket.query_params.get("token")
        authorized_host = False
        if ticket:
            meta = ws_ticket_store.consume(ticket, scope="room", resource_id=room_code)
            authorized_host = bool(meta and str(meta.get("user_id", "")) == room.host_user_id)
        elif token:
            try:
                p = decode_access_token(token)
                authorized_host = str(p.get("sub", "")) == room.host_user_id
            except Exception:
                authorized_host = False
        if not authorized_host:
            role = "readonly"
    pref_translation = websocket.query_params.get("translation") or None

    await websocket.accept()
    client_id = str(uuid.uuid4())
    await mgr.join(
        room_code=room_code,
        client_id=client_id,
        display_name=display_name,
        role=role,
        preferred_translation=pref_translation,
        websocket=websocket,
    )

    # Send existing finalized transcript history to late joiner
    factory = get_session_factory()
    async with factory() as db:
        seg_res = await db.execute(
            select(TranscriptSegment)
            .where(TranscriptSegment.session_id == room.session_id)
            .order_by(TranscriptSegment.seq_index)
        )
        history = [
            {
                "id": s.id,
                "start_time": s.start_time,
                "end_time": s.end_time,
                "text": s.text,
                "translated_text": s.translated_text,
                "translation_language": s.translation_language,
                "language": s.language,
                "speaker_label": s.speaker_label,
                "confidence": s.confidence,
                "is_final": True,
            }
            for s in seg_res.scalars().all()
        ]
    await websocket.send_json({"type": "room_history", "room": room.summary(), "segments": history})

    translator = get_translator()
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if msg.get("type") == "set_translation":
                pref = msg.get("target") or None
                p = room.participants.get(client_id)
                if p:
                    p.preferred_translation = pref
                await websocket.send_json({"type": "translation_pref_ack", "target": pref})
            elif msg.get("type") == "translate_segment" and msg.get("text") and msg.get("target"):
                tr = await translator.translate(
                    msg["text"],
                    source_lang=msg.get("source_lang", "auto"),
                    target_lang=msg["target"],
                )
                await websocket.send_json(
                    {
                        "type": "room_personal_translation",
                        "segment_id": msg.get("segment_id"),
                        "translated_text": tr.translated_text,
                        "target": msg["target"],
                        "uncertain": tr.uncertain,
                        "note": tr.note,
                    }
                )
    except WebSocketDisconnect:
        pass
    finally:
        await mgr.leave(room_code, client_id)
