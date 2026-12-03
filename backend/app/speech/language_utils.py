"""Multilingual script analysis, code-switching detection, and critical entity extraction."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

SCRIPT_RANGES = {
    "te": (0x0C00, 0x0C7F),  # Telugu
    "hi": (0x0900, 0x097F),  # Devanagari (Hindi/Marathi)
    "ta": (0x0B80, 0x0BFF),  # Tamil
}

SUPPORTED_LANGUAGES = {
    "auto": "Auto-Detect (Multilingual)",
    "en": "English",
    "te": "Telugu (తెలుగు)",
    "hi": "Hindi (हिन्दी)",
    "ta": "Tamil (தமிழ்)",
}


@dataclass
class DetectedEntity:
    """Critical information span highlighted in confidence-aware captions."""

    entity_type: str  # phone | date | time | deadline | number | name | low_confidence
    text: str
    start_char: int
    end_char: int
    confidence: float
    needs_confirmation: bool

    def to_dict(self) -> dict:
        return asdict(self)


def analyze_scripts(text: str) -> dict:
    """Analyze character scripts present in text to detect code-switching."""
    counts = {"en": 0, "te": 0, "hi": 0, "ta": 0}
    for ch in text:
        cp = ord(ch)
        if ("A" <= ch <= "Z") or ("a" <= ch <= "z"):
            counts["en"] += 1
        else:
            for lang, (lo, hi) in SCRIPT_RANGES.items():
                if lo <= cp <= hi:
                    counts[lang] += 1
                    break

    total_alpha = sum(counts.values())
    if total_alpha == 0:
        return {
            "scripts": [],
            "ratios": {},
            "code_switched": False,
            "dominant_script": None,
        }

    ratios = {k: round(v / total_alpha, 3) for k, v in counts.items() if v > 0}
    # A secondary script with >= 2 chars or >= 8% presence indicates code-switching
    active_scripts = [
        k for k, v in counts.items() if v >= 2 and (v / total_alpha >= 0.08 or len(ratios) >= 2)
    ]
    dominant = max(counts, key=lambda k: counts[k]) if total_alpha > 0 else None
    return {
        "scripts": active_scripts,
        "ratios": ratios,
        "code_switched": len(active_scripts) >= 2,
        "dominant_script": dominant,
    }


def evaluate_language_certainty(
    text: str,
    detected_lang: str,
    model_prob: float,
    requested_lang: str = "auto",
) -> tuple[str, float, bool, bool]:
    """Return (resolved_lang, calibrated_prob, language_uncertain, code_switched)."""
    script_info = analyze_scripts(text)
    code_switched = bool(script_info["code_switched"])
    dominant = script_info["dominant_script"]

    resolved = detected_lang or "en"
    if requested_lang != "auto" and not code_switched:
        resolved = requested_lang

    uncertain = False
    if model_prob < 0.60:
        uncertain = True
    # Flag mismatch if non-Latin script dominates yet Whisper tagged English (or vice-versa)
    if dominant in {"te", "hi", "ta"} and resolved == "en" and not code_switched:
        uncertain = True
        resolved = dominant

    return resolved, round(float(model_prob), 3), uncertain, code_switched


_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("phone", re.compile(r"(?:\+?\d[\d\-\s]{7,13}\d)")),
    (
        "deadline",
        re.compile(
            r"\b(?:by\s+(?:today|tomorrow|tonight|monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
            r"eod|end of day|next week|\d{1,2}(?::\d{2})?\s*(?:am|pm)|evening|morning|afternoon)|"
            r"deadline(?:\s+is)?\s+[^,.!?]{2,30})\b",
            re.IGNORECASE,
        ),
    ),
    (
        "date",
        re.compile(
            r"\b(?:\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?|"
            r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
            r"jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
            r"\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?|"
            r"today|tomorrow|yesterday|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "time",
        re.compile(r"\b\d{1,2}(?::\d{2})\s*(?:am|pm|hrs|ist)?\b|\b\d{1,2}\s*(?:am|pm)\b", re.IGNORECASE),
    ),
    (
        "number",
        re.compile(r"(?:[₹$€]\s?\d[\d,]*(?:\.\d+)?|\b\d[\d,]*(?:\.\d+)?\s*(?:%|percent|lakhs?|crores?|k|m|gb|ms|hz)\b|\b\d+(?:\.\d+)?\b)", re.IGNORECASE),
    ),
]

_STOP_PROPER = {
    "The", "This", "That", "We", "You", "They", "He", "She", "It", "I", "In", "On",
    "At", "By", "For", "To", "From", "And", "But", "Or", "If", "Yes", "No", "Okay",
    "Please", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday",
    "Sunday", "January", "February", "March", "April", "May", "June", "July",
    "August", "September", "October", "November", "December", "Today", "Tomorrow",
    "Speaker", "English", "Telugu", "Hindi", "Tamil",
}


def extract_critical_entities(
    text: str,
    words: list[dict] | None = None,
    segment_confidence: float = 0.8,
) -> list[dict]:
    """Identify critical entities and low-confidence spans for confirmation highlighting."""
    entities: list[DetectedEntity] = []
    seen_spans: set[tuple[int, int, str]] = set()

    for entity_type, pattern in _PATTERNS:
        for m in pattern.finditer(text):
            span = (m.start(), m.end(), entity_type)
            if span not in seen_spans:
                seen_spans.add(span)
                entities.append(
                    DetectedEntity(
                        entity_type=entity_type,
                        text=m.group(0),
                        start_char=m.start(),
                        end_char=m.end(),
                        confidence=round(segment_confidence, 3),
                        needs_confirmation=segment_confidence < 0.78,
                    )
                )

    # Mid-sentence capitalized tokens often represent participant/project names
    for m in re.finditer(r"(?<!^)(?<![.!?]\s)\b([A-Z][a-z]{2,20})\b", text):
        token = m.group(1)
        if token in _STOP_PROPER:
            continue
        span = (m.start(), m.end(), "name")
        if span not in seen_spans:
            seen_spans.add(span)
            entities.append(
                DetectedEntity(
                    entity_type="name",
                    text=token,
                    start_char=m.start(),
                    end_char=m.end(),
                    confidence=round(segment_confidence, 3),
                    needs_confirmation=segment_confidence < 0.78,
                )
            )

    # Flag low-confidence individual words from ASR word-level probabilities
    if words:
        cursor = 0
        for w in words:
            w_text = str(w.get("word", "")).strip()
            prob = float(w.get("probability", 1.0))
            if not w_text:
                continue
            pos = text.find(w_text, cursor)
            if pos != -1:
                cursor = pos + len(w_text)
                if prob < 0.55:
                    entities.append(
                        DetectedEntity(
                            entity_type="low_confidence",
                            text=w_text,
                            start_char=pos,
                            end_char=pos + len(w_text),
                            confidence=round(prob, 3),
                            needs_confirmation=True,
                        )
                    )

    entities.sort(key=lambda e: e.start_char)
    return [e.to_dict() for e in entities]
