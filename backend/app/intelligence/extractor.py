"""Automatic Action Item extraction and structured Meeting Summary generation."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

import httpx

from app.config import get_settings


def _format_ts(seconds: float) -> str:
    mins = int(seconds // 60)
    secs = int(seconds % 60)
    return f"{mins:02d}:{secs:02d}"


@dataclass
class ExtractedActionItem:
    task: str
    assignee: str
    deadline: str
    priority: str
    source_timestamp: float
    source_quote: str


_DEADLINE_RE = re.compile(
    r"\b(?:by|before|until|due|on)\s+("
    r"(?:today|tomorrow|tonight|monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
    r"eod|end of day|next week|this week|this weekend)"
    r"(?:\s+(?:morning|afternoon|evening|night|at\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?))?"
    r"|\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?"
    r"|\d{1,2}(?::\d{2})?\s*(?:am|pm)"
    r")",
    re.IGNORECASE,
)

_ACTION_VERBS = (
    "complete", "finish", "prepare", "send", "deploy", "fix", "review", "update",
    "create", "schedule", "share", "submit", "verify", "test", "upload", "implement",
    "build", "check", "write", "follow up", "arrange", "finalize", "confirm",
)

_ACTION_TRIGGER_RE = re.compile(
    r"\b(?:need to|needs to|have to|has to|must|should|will|please|action item|todo|assigned to|"
    + "|".join(re.escape(v) for v in _ACTION_VERBS)
    + r")\b",
    re.IGNORECASE,
)

_PRIORITY_HIGH_RE = re.compile(r"\b(?:urgent|asap|critical|immediately|priority|blocker|today|tonight)\b", re.IGNORECASE)
_PRIORITY_LOW_RE = re.compile(r"\b(?:whenever|eventually|low priority|nice to have|later)\b", re.IGNORECASE)


def extract_action_items_from_segments(segments: list[dict]) -> list[ExtractedActionItem]:
    """Extract structured action items without fabricating missing assignees or deadlines."""
    items: list[ExtractedActionItem] = []
    seen_tasks: set[str] = set()

    for seg in segments:
        text = str(seg.get("text", "")).strip()
        if not text:
            continue
        speaker = str(seg.get("speaker_label", "Speaker 1"))
        start_time = float(seg.get("start_time", 0.0))

        # Split into candidate sentences
        for sentence in re.split(r"(?<=[.!?])\s+", text):
            sent = sentence.strip()
            if len(sent) < 10:
                continue
            if not _ACTION_TRIGGER_RE.search(sent):
                continue
            # Avoid pure questions unless clearly requesting a task ("Could you please...")
            if sent.endswith("?") and not re.search(r"\b(?:please|can you|could you|will you)\b", sent, re.IGNORECASE):
                continue

            # Pattern 1: "Tejas, complete the backend by Thursday evening."
            assignee = "Unspecified"
            direct_addr = re.match(r"^([A-Z][a-z]{1,20})\s*,\s*(.+)$", sent)
            task_body = sent
            if direct_addr:
                candidate_name = direct_addr.group(1)
                if candidate_name.lower() not in {
                    "please", "okay", "ok", "actually", "basically", "well", "hey", "hi",
                    "yes", "no", "so", "also", "sure", "thanks", "alright", "first",
                    "second", "finally", "however", "meanwhile", "therefore", "today", "tomorrow",
                }:
                    assignee = candidate_name
                    task_body = direct_addr.group(2).strip()

            # Pattern 2: "<Name> will/needs to/should <verb>..."
            if assignee == "Unspecified":
                subj = re.match(
                    r"^([A-Z][a-z]{1,20})\s+(?:will|needs? to|has to|have to|should|must|can)\s+(.+)$",
                    sent,
                )
                if subj and subj.group(1) not in {"We", "They", "You", "Someone", "Everyone", "This", "That", "It"}:
                    assignee = subj.group(1)
                    task_body = subj.group(2).strip()

            # Pattern 3: First-person commitment "I will ..." -> speaker label
            if assignee == "Unspecified" and re.match(r"^(?:I'll|I will|I need to|I am going to)\b", sent, re.IGNORECASE):
                assignee = speaker

            deadline_match = _DEADLINE_RE.search(sent)
            deadline = deadline_match.group(1).strip() if deadline_match else "Unspecified"

            # Clean task phrase
            task_clean = re.sub(r"^(?:please\s+|you\s+need\s+to\s+|we\s+need\s+to\s+|to\s+)", "", task_body, flags=re.IGNORECASE)
            if deadline_match:
                task_clean = task_clean.replace(deadline_match.group(0), "").strip(" ,.")
            task_clean = task_clean.strip(" .!?")
            if len(task_clean) < 4:
                continue
            task_title = task_clean[0].upper() + task_clean[1:]

            key = task_title.lower()
            if key in seen_tasks:
                continue
            seen_tasks.add(key)

            if _PRIORITY_HIGH_RE.search(sent):
                priority = "high"
            elif _PRIORITY_LOW_RE.search(sent):
                priority = "low"
            else:
                priority = "medium"

            items.append(
                ExtractedActionItem(
                    task=task_title,
                    assignee=assignee,
                    deadline=deadline,
                    priority=priority,
                    source_timestamp=start_time,
                    source_quote=sent,
                )
            )

    return items


def _extractive_summary(segments: list[dict]) -> dict:
    """Deterministic extractive meeting summary with supporting timestamp citations."""
    if not segments:
        return {
            "overview": "No finalized transcript segments available to summarize yet.",
            "discussion_points": [],
            "decisions": [],
            "unresolved_issues": [],
            "questions": [],
            "follow_ups": [],
            "generator_type": "extractive",
        }

    speakers = sorted({str(s.get("speaker_label", "Speaker 1")) for s in segments})
    languages = sorted({str(s.get("language", "en")) for s in segments})
    total_dur = max(float(s.get("end_time", 0.0)) for s in segments)

    discussion_points: list[dict] = []
    decisions: list[dict] = []
    unresolved: list[dict] = []
    questions: list[dict] = []
    follow_ups: list[dict] = []

    decision_re = re.compile(r"\b(?:decided|agreed|approved|confirmed|finalized|let's go with|we will use|plan is)\b", re.IGNORECASE)
    unresolved_re = re.compile(r"\b(?:pending|blocked|issue|problem|unclear|not sure|still need|wait(?:ing)? on|tbd|unresolved)\b", re.IGNORECASE)
    followup_re = re.compile(r"\b(?:follow up|next step|tomorrow|next week|by\s+(?:monday|tuesday|wednesday|thursday|friday|eod)|send|share|schedule)\b", re.IGNORECASE)

    for seg in segments:
        text = str(seg.get("text", "")).strip()
        if not text:
            continue
        ts = float(seg.get("start_time", 0.0))
        spk = str(seg.get("speaker_label", "Speaker 1"))
        ref = {"text": text, "speaker": spk, "timestamp": round(ts, 2), "timestamp_label": _format_ts(ts)}

        if "?" in text:
            questions.append(ref)
        if decision_re.search(text):
            decisions.append(ref)
        if unresolved_re.search(text):
            unresolved.append(ref)
        if followup_re.search(text):
            follow_ups.append(ref)

        # Pick informative statements as key discussion points
        if len(text.split()) >= 5 and len(discussion_points) < 8:
            discussion_points.append(ref)

    overview = (
        f"Captured {len(segments)} transcript segments over {_format_ts(total_dur)} "
        f"involving {len(speakers)} speaker(s) ({', '.join(speakers[:5])}). "
        f"Detected language(s): {', '.join(languages)}."
    )

    return {
        "overview": overview,
        "discussion_points": discussion_points[:8],
        "decisions": decisions[:6],
        "unresolved_issues": unresolved[:6],
        "questions": questions[:6],
        "follow_ups": follow_ups[:6],
        "generator_type": "extractive",
    }


async def generate_meeting_summary(segments: list[dict]) -> dict:
    """Generate a structured summary using optional local Ollama LLM, with extractive fallback."""
    base_summary = _extractive_summary(segments)
    if not segments:
        return base_summary

    settings = get_settings()
    transcript_block = "\n".join(
        f"[{_format_ts(float(s.get('start_time', 0)))}] {s.get('speaker_label', 'Speaker 1')}: {s.get('text', '')}"
        for s in segments[:80]
    )

    prompt = (
        "Summarize the following meeting transcript strictly from the text provided. "
        "Every item must cite a timestamp like [01:15]. Do not invent facts. "
        "Return valid JSON with keys: overview (string), discussion_points (list of {text, timestamp_label}), "
        "decisions (list), unresolved_issues (list), questions (list), follow_ups (list).\n\n"
        f"{transcript_block}"
    )

    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.post(
                f"{settings.ollama_base_url}/api/generate",
                json={
                    "model": settings.ollama_model,
                    "prompt": prompt,
                    "stream": False,
                    "format": "json",
                    "options": {"temperature": 0.1},
                },
            )
            if resp.status_code == 200:
                raw = resp.json().get("response", "")
                parsed = json.loads(raw)
                if isinstance(parsed, dict) and parsed.get("overview"):
                    return {
                        "overview": str(parsed.get("overview", base_summary["overview"])),
                        "discussion_points": parsed.get("discussion_points", base_summary["discussion_points"]),
                        "decisions": parsed.get("decisions", base_summary["decisions"]),
                        "unresolved_issues": parsed.get("unresolved_issues", base_summary["unresolved_issues"]),
                        "questions": parsed.get("questions", base_summary["questions"]),
                        "follow_ups": parsed.get("follow_ups", base_summary["follow_ups"]),
                        "generator_type": f"ollama:{settings.ollama_model}",
                    }
    except Exception:
        pass

    return base_summary
