"""Intelligent Study Mode, Real-Time Catch-Up, and Live Important Info / Decision extractors."""

from __future__ import annotations

import io
import re
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

_DECISION_PATTERNS = [
    re.compile(r"\b(?:we decided|decision is|agreed to|approved|let's finalize|finalized|concluded that|we will use|go with)\b", re.I),
]
_COMMITMENT_PATTERNS = [
    re.compile(r"\b(?:i will|i'll|we will|we'll|promised to|make sure to|need to submit|must deliver|remember to)\b", re.I),
]
_DEADLINE_PAT = re.compile(
    r"\b(?:by\s+(?:today|tomorrow|tonight|monday|tuesday|wednesday|thursday|friday|saturday|sunday|eod|next week|\d{1,2}\s*(?:am|pm))|deadline\s+is\s+[^,.!?]{2,35})\b",
    re.I,
)
_MONEY_PAT = re.compile(r"(?:[₹$€£]\s?\d[\d,]*(?:\.\d+)?|\b\d[\d,]*(?:\.\d+)?\s*(?:rupees|inr|usd|dollars?|lakhs?|crores?)\b)", re.I)
_DEFINITION_PAT = re.compile(r"^([A-Z][A-Za-z0-9\s\-]{2,40})\s+(?:is defined as|refers to|means|stands for|is the process of)\s+(.+)$", re.I)
_FORMULA_PAT = re.compile(r"([A-Za-z0-9_]+\s*=\s*[^,.!?]{2,50}|\b\d+(?:\.\d+)?\s*[+\-*/^×÷]\s*\d+(?:\.\d+)?(?:\s*=\s*[\d.]+)?)")


def extract_live_facts_and_decisions(
    text: str,
    *,
    start_time: float,
    speaker_label: str = "Speaker 1",
) -> tuple[list[dict], list[dict]]:
    """Deterministically extract candidate facts and decisions from a finalized caption turn."""
    facts: list[dict] = []
    decisions: list[dict] = []
    clean = " ".join(text.strip().split())
    if not clean:
        return facts, decisions

    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", clean) if len(s.strip()) >= 6]
    if not sentences:
        sentences = [clean]

    for sent in sentences:
        if any(p.search(sent) for p in _DECISION_PATTERNS):
            title = sent[:72] + ("..." if len(sent) > 72 else "")
            decisions.append(
                {
                    "title": title,
                    "description": sent,
                    "speaker_label": speaker_label,
                    "source_timestamp": round(start_time, 2),
                    "source_quote": sent,
                }
            )

        if sent.endswith("?"):
            facts.append(
                {
                    "category": "question",
                    "text": sent,
                    "speaker_label": speaker_label,
                    "source_timestamp": round(start_time, 2),
                    "source_quote": sent,
                }
            )
        if _MONEY_PAT.search(sent):
            facts.append(
                {
                    "category": "amount",
                    "text": sent,
                    "speaker_label": speaker_label,
                    "source_timestamp": round(start_time, 2),
                    "source_quote": sent,
                }
            )
        elif _DEADLINE_PAT.search(sent):
            facts.append(
                {
                    "category": "date",
                    "text": sent,
                    "speaker_label": speaker_label,
                    "source_timestamp": round(start_time, 2),
                    "source_quote": sent,
                }
            )
        elif any(p.search(sent) for p in _COMMITMENT_PATTERNS):
            facts.append(
                {
                    "category": "commitment",
                    "text": sent,
                    "speaker_label": speaker_label,
                    "source_timestamp": round(start_time, 2),
                    "source_quote": sent,
                }
            )

    return facts[:5], decisions[:3]


def generate_catch_up(
    segments: list[dict],
    *,
    decisions: list[dict] | None = None,
    action_items: list[dict] | None = None,
    window_minutes: float | None = 5.0,
    start_sec: float | None = None,
    end_sec: float | None = None,
) -> dict:
    """Produce a concise, source-grounded Catch-Me-Up brief for an arbitrary time slice."""
    if not segments:
        return {
            "window_label": "No speech recorded yet",
            "segment_count": 0,
            "summary": "No finalized transcript turns available in this window yet.",
            "key_points": [],
            "decisions": [],
            "open_questions": [],
            "action_items": [],
            "speakers_active": [],
        }

    latest_t = max(float(s.get("end_time", 0.0)) for s in segments)
    if start_sec is not None and end_sec is not None:
        win_start, win_end = float(start_sec), float(end_sec)
        label = f"Custom {int(win_start // 60):02d}:{int(win_start % 60):02d} – {int(win_end // 60):02d}:{int(win_end % 60):02d}"
    else:
        mins = float(window_minutes or 5.0)
        win_end = latest_t
        win_start = max(0.0, latest_t - mins * 60.0)
        label = f"Last {int(mins) if mins.is_integer() else mins} min"

    slice_segs = [
        s for s in segments if float(s.get("end_time", 0.0)) >= win_start and float(s.get("start_time", 0.0)) <= win_end
    ]
    if not slice_segs:
        slice_segs = segments[-5:]

    speakers_active = sorted({str(s.get("speaker_label", "Speaker 1")) for s in slice_segs})
    key_points = [
        f"[{int(float(s.get('start_time', 0)) // 60):02d}:{int(float(s.get('start_time', 0)) % 60):02d}] {s.get('speaker_label', 'Speaker 1')}: {s.get('text', '')}"
        for s in slice_segs[-6:]
    ]
    open_questions = [
        str(s.get("text", "")).strip()
        for s in slice_segs
        if "?" in str(s.get("text", ""))
    ][:5]

    rel_decisions = [
        d
        for d in (decisions or [])
        if float(d.get("source_timestamp", 0.0)) >= win_start
    ][:5]
    rel_actions = [
        a
        for a in (action_items or [])
        if float(a.get("source_timestamp", 0.0)) >= win_start
    ][:5]

    summary_text = (
        f"Covering {len(slice_segs)} turns ({label}) across {', '.join(speakers_active)}. "
        f"Detected {len(rel_decisions)} decision(s), {len(open_questions)} question(s), and {len(rel_actions)} action item(s)."
    )

    return {
        "window_label": label,
        "window_start_sec": round(win_start, 2),
        "window_end_sec": round(win_end, 2),
        "segment_count": len(slice_segs),
        "summary": summary_text,
        "key_points": key_points,
        "decisions": rel_decisions,
        "open_questions": open_questions,
        "action_items": rel_actions,
        "speakers_active": speakers_active,
    }


def generate_study_materials(session_title: str, segments: list[dict]) -> dict:
    """Build structured study notes, topic summaries, definitions, formulas, flashcards, and labeled practice Qs."""
    notes: list[dict] = []
    definitions: list[dict] = []
    formulas: list[dict] = []
    flashcards: list[dict] = []
    practice_questions: list[dict] = []

    for idx, seg in enumerate(segments):
        text = " ".join(str(seg.get("text", "")).split())
        ts = float(seg.get("start_time", 0.0))
        spk = str(seg.get("speaker_label", "Speaker 1"))
        if not text:
            continue

        ts_label = f"{int(ts // 60):02d}:{int(ts % 60):02d}"
        notes.append({"timestamp": ts, "timestamp_label": ts_label, "speaker": spk, "text": text})

        for m_def in _DEFINITION_PAT.finditer(text):
            term = m_def.group(1).strip()
            defn = m_def.group(2).strip()
            definitions.append({"term": term, "definition": defn, "timestamp_label": ts_label})
            flashcards.append(
                {
                    "id": f"fc-{idx}-{len(flashcards)}",
                    "front": f"Define: {term}",
                    "back": f"{defn} (from [{ts_label}])",
                    "source_timestamp": ts,
                }
            )
            practice_questions.append(
                {
                    "id": f"pq-{len(practice_questions)}",
                    "question": f"According to the lecture [{ts_label}], what does {term} refer to?",
                    "suggested_answer": defn,
                    "ai_generated": True,
                    "verification_notice": "AI-generated practice question derived locally — verify against original lecture notes.",
                }
            )

        for m_fmt in _FORMULA_PAT.finditer(text):
            expr = m_fmt.group(1).strip()
            formulas.append({"expression": expr, "context": text, "timestamp_label": ts_label})

        if "?" in text and len(practice_questions) < 8:
            practice_questions.append(
                {
                    "id": f"pq-{len(practice_questions)}",
                    "question": f"Discussion Question raised at [{ts_label}]: {text}",
                    "suggested_answer": "Review subsequent segment explanations in notes.",
                    "ai_generated": True,
                    "verification_notice": "Extracted/formatted locally from session speech.",
                }
            )

    # Ensure useful topic summary + flashcards even when formal "X is defined as Y" phrasing wasn't used
    topic_summaries: list[dict] = []
    chunk_size = max(1, min(6, len(notes)))
    for i in range(0, len(notes), chunk_size):
        block = notes[i : i + chunk_size]
        if not block:
            continue
        topic_summaries.append(
            {
                "section": f"Part {len(topic_summaries) + 1} ({block[0]['timestamp_label']}–{block[-1]['timestamp_label']})",
                "summary": " ".join(b["text"] for b in block[:3]),
            }
        )

    if not flashcards and notes:
        for idx, note in enumerate(notes[:5]):
            flashcards.append(
                {
                    "id": f"fc-key-{idx}",
                    "front": f"Key point covered by {note['speaker']} at [{note['timestamp_label']}]",
                    "back": note["text"],
                    "source_timestamp": note["timestamp"],
                }
            )

    return {
        "session_title": session_title,
        "note_count": len(notes),
        "topic_summaries": topic_summaries,
        "notes": notes,
        "definitions": definitions,
        "formulas": formulas,
        "flashcards": flashcards,
        "practice_questions": practice_questions,
    }


def export_study_markdown(study: dict) -> bytes:
    lines = [f"# Study Pack: {study.get('session_title', 'Speakify Session')}", ""]
    if study.get("topic_summaries"):
        lines.append("## Topic Summaries")
        for t in study["topic_summaries"]:
            lines.append(f"- **{t['section']}**: {t['summary']}")
        lines.append("")
    if study.get("definitions"):
        lines.append("## Key Definitions")
        for d in study["definitions"]:
            lines.append(f"- **{d['term']}** [{d['timestamp_label']}]: {d['definition']}")
        lines.append("")
    if study.get("formulas"):
        lines.append("## Formulas & Quantitative Expressions")
        for f in study["formulas"]:
            lines.append(f"- `{f['expression']}` ([{f['timestamp_label']}])")
        lines.append("")
    if study.get("flashcards"):
        lines.append("## Flashcards")
        for fc in study["flashcards"]:
            lines.append(f"- **Q:** {fc['front']}  \n  **A:** {fc['back']}")
        lines.append("")
    if study.get("practice_questions"):
        lines.append("## Practice Questions (AI-Generated — Verify Against Source Notes)")
        for pq in study["practice_questions"]:
            lines.append(f"- **{pq['question']}**\n  *Suggested Answer:* {pq['suggested_answer']}")
        lines.append("")
    return "\n".join(lines).encode("utf-8")


def export_study_pdf(study: dict) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=letter, title=f"Study Pack - {study.get('session_title', '')}")
    styles = getSampleStyleSheet()
    story = [
        Paragraph(escape(f"Study Pack: {study.get('session_title', 'Session')}"), styles["Title"]),
        Spacer(1, 10),
    ]
    for section_title, key, formatter in [
        ("Topic Summaries", "topic_summaries", lambda x: f"<b>{x['section']}</b>: {x['summary']}"),
        ("Key Definitions", "definitions", lambda x: f"<b>{x['term']}</b> [{x['timestamp_label']}]: {x['definition']}"),
        ("Formulas", "formulas", lambda x: f"{x['expression']} ([{x['timestamp_label']}])"),
        ("Flashcards", "flashcards", lambda x: f"<b>Q:</b> {x['front']}<br/><b>A:</b> {x['back']}"),
        ("Practice Questions (Verify Locally)", "practice_questions", lambda x: f"<b>{x['question']}</b><br/>Answer: {x['suggested_answer']}"),
    ]:
        items = study.get(key) or []
        if items:
            story.append(Paragraph(escape(section_title), styles["Heading2"]))
            for item in items:
                story.append(Paragraph(formatter(item), styles["Normal"]))
                story.append(Spacer(1, 5))
    doc.build(story)
    return buf.getvalue()
