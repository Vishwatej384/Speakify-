"""Multilingual script analysis, constrained language hysteresis, silence filtering, and entity extraction."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

SCRIPT_RANGES: dict[str, tuple[int, int]] = {
    "te": (0x0C00, 0x0C7F),  # Telugu
    "hi": (0x0900, 0x097F),  # Devanagari (Hindi/Marathi)
    "ta": (0x0B80, 0x0BFF),  # Tamil
}

# Extended Unicode blocks used to detect unexpected script hallucinations (e.g., Urdu/Arabic during English speech)
ALL_SCRIPT_BLOCKS: dict[str, list[tuple[int, int]]] = {
    "telugu": [(0x0C00, 0x0C7F)],
    "devanagari": [(0x0900, 0x097F)],
    "tamil": [(0x0B80, 0x0BFF)],
    "arabic_urdu": [(0x0600, 0x06FF), (0x0750, 0x077F), (0xFB50, 0xFDFF), (0xFE70, 0xFEFF)],
    "cyrillic": [(0x0400, 0x04FF)],
    "cjk": [(0x4E00, 0x9FFF), (0x3040, 0x30FF)],
    "hangul": [(0xAC00, 0xD7AF)],
    "bengali": [(0x0980, 0x09FF)],
    "kannada": [(0x0C80, 0x0CFF)],
    "malayalam": [(0x0D00, 0x0D7F)],
    "gujarati": [(0x0A80, 0x0AFF)],
    "gurmukhi": [(0x0A00, 0x0A7F)],
}

LANG_TO_SCRIPT_KEY: dict[str, str] = {
    "en": "latin",
    "te": "telugu",
    "hi": "devanagari",
    "ta": "tamil",
    "ur": "arabic_urdu",
    "ar": "arabic_urdu",
}

SUPPORTED_LANGUAGES = {
    "en": "English",
    "te": "Telugu (తెలుగు)",
    "hi": "Hindi (हिन्दी)",
    "ta": "Tamil (தமிழ்)",
    "auto": "Auto-Detect (Unrestricted)",
}

# Known Whisper silence/noise hallucinations (case-insensitive normalized phrases)
_SILENCE_HALLUCINATION_PHRASES = {
    "thank you",
    "thank you.",
    "thanks for watching",
    "thanks for watching.",
    "thanks for listening",
    "please subscribe",
    "subscribe",
    "subtitles by",
    "amara.org",
    "you",
    "you.",
    "bye",
    "bye.",
    "mbc",
    "...",
    ".",
}


@dataclass
class DetectedEntity:
    """Critical information span highlighted in confidence-aware captions."""

    entity_type: str  # phone | date | time | deadline | money | number | name | low_confidence
    text: str
    start_char: int
    end_char: int
    confidence: float
    needs_confirmation: bool

    def to_dict(self) -> dict:
        return asdict(self)


def count_script_blocks(text: str) -> dict[str, int]:
    """Count characters across Latin and major Unicode script blocks."""
    counts: dict[str, int] = {"latin": 0}
    for key in ALL_SCRIPT_BLOCKS:
        counts[key] = 0

    for ch in text:
        if ("A" <= ch <= "Z") or ("a" <= ch <= "z"):
            counts["latin"] += 1
            continue
        cp = ord(ch)
        for name, ranges in ALL_SCRIPT_BLOCKS.items():
            if any(lo <= cp <= hi for lo, hi in ranges):
                counts[name] += 1
                break

    return {k: v for k, v in counts.items() if v > 0}


def detect_unexpected_scripts(
    text: str,
    *,
    expected_languages: list[str] | None = None,
    constraint_mode: str = "single",
) -> dict:
    """Detect characters belonging to scripts outside the configured session languages."""
    counts = count_script_blocks(text)
    total_alpha = sum(counts.values())
    if total_alpha == 0:
        return {
            "unexpected": False,
            "unexpected_scripts": [],
            "unexpected_ratio": 0.0,
            "script_counts": {},
        }

    if constraint_mode == "unrestricted":
        # Even in unrestricted mode, flag Cyrillic/CJK/Arabic-Urdu if explicitly mixed inconsistently,
        # or leave allowed unless requested; only non-Indic scripts with tiny stray presence stay noted.
        allowed = set(counts.keys())
    else:
        langs = expected_languages or ["en"]
        allowed = {LANG_TO_SCRIPT_KEY[lang] for lang in langs if lang in LANG_TO_SCRIPT_KEY}
        # Allow brief Latin technical/acronym tokens inside single non-Latin sessions if <= 25%
        if len(langs) == 1 and langs[0] in {"te", "hi", "ta"} and counts.get("latin", 0) / total_alpha <= 0.25:
            allowed.add("latin")

    unexpected_counts = {k: v for k, v in counts.items() if k not in allowed and v >= 2}
    unexpected_total = sum(unexpected_counts.values())
    unexpected_ratio = round(unexpected_total / total_alpha, 3)

    # Trigger unexpected flag if >= 2 chars AND (>= 8% ratio or a foreign script like arabic_urdu/cjk/cyrillic)
    foreign_hit = any(
        k in {"arabic_urdu", "cyrillic", "cjk", "hangul", "bengali", "kannada", "malayalam", "gujarati", "gurmukhi"}
        for k in unexpected_counts
    )
    unexpected = bool(unexpected_counts) and (foreign_hit or unexpected_ratio >= 0.08)

    return {
        "unexpected": unexpected,
        "unexpected_scripts": sorted(unexpected_counts.keys()),
        "unexpected_ratio": unexpected_ratio,
        "script_counts": counts,
    }


def is_silence_hallucination(
    text: str,
    *,
    speech_frame_ratio: float,
    rms: float,
    avg_logprob: float,
    no_speech_prob: float,
) -> bool:
    """Detect common Whisper silence/noise hallucinations before emitting captions."""
    cleaned = " ".join(text.strip().split())
    if not cleaned:
        return True

    # Pure punctuation or single symbol
    if not any(ch.isalnum() or ord(ch) > 0x0900 for ch in cleaned):
        return True

    lower = cleaned.lower()
    if lower in _SILENCE_HALLUCINATION_PHRASES and (speech_frame_ratio < 0.28 or no_speech_prob > 0.45):
        return True

    if speech_frame_ratio < 0.08 and rms < 0.01:
        return True

    if no_speech_prob > 0.72 and avg_logprob < -1.15:
        return True

    if any(marker in lower for marker in ("subtitles by", "amara.org", "thanks for watching")):
        if no_speech_prob > 0.35 or avg_logprob < -0.9:
            return True

    return False


@dataclass
class LanguageHysteresisTracker:
    """Constrained language ID with hysteresis to prevent language flickering on short chunks."""

    constraint_mode: str = "single"  # single | constrained_multi | unrestricted
    expected_languages: list[str] = field(default_factory=lambda: ["en"])
    primary_language: str = "en"
    hysteresis_margin: float = 0.14
    active_language: str = ""

    def __post_init__(self) -> None:
        if not self.expected_languages:
            self.expected_languages = [self.primary_language or "en"]
        if self.primary_language not in self.expected_languages and self.constraint_mode != "unrestricted":
            self.expected_languages = [self.primary_language] + self.expected_languages
        if not self.active_language:
            self.active_language = self.primary_language

    def update_config(
        self,
        *,
        constraint_mode: str | None = None,
        expected_languages: list[str] | None = None,
        primary_language: str | None = None,
    ) -> None:
        if constraint_mode is not None:
            self.constraint_mode = constraint_mode
        if primary_language is not None:
            self.primary_language = primary_language
        if expected_languages is not None:
            self.expected_languages = expected_languages or [self.primary_language]
        if self.primary_language not in self.expected_languages and self.constraint_mode != "unrestricted":
            self.expected_languages = [self.primary_language] + self.expected_languages
        if self.active_language not in self.expected_languages:
            self.active_language = self.primary_language

    def select_decoding_language(
        self,
        lang_probs: dict[str, float] | None,
        *,
        snr_db: float = 15.0,
        rms: float = 0.05,
    ) -> tuple[str | None, dict]:
        """Choose the Whisper decoding language constrained by session policy and hysteresis."""
        if self.constraint_mode == "single":
            self.active_language = self.primary_language
            return self.primary_language, {
                "mode": "single",
                "selected": self.primary_language,
                "switched": False,
                "hysteresis_held": False,
            }

        if self.constraint_mode == "unrestricted":
            return None, {
                "mode": "unrestricted",
                "selected": None,
                "switched": False,
                "hysteresis_held": False,
            }

        # Constrained multilingual mode
        if not lang_probs or snr_db < 3.0 or rms < 0.01:
            return self.active_language, {
                "mode": "constrained_multi",
                "selected": self.active_language,
                "switched": False,
                "hysteresis_held": True,
                "reason": "low acoustic confidence; holding active language",
            }

        expected_probs = {lang: round(float(lang_probs.get(lang, 0.0)), 4) for lang in self.expected_languages}

        # Acoustic family prior: Whisper often splits South-Asian phonetics across Indic language tokens
        # (e.g. 'hi'/'kn'/'ta'/'ml') when 'te' is the expected regional language and P('en') is low.
        indic_family = ("te", "hi", "ta", "kn", "ml", "mr", "gu", "pa", "bn")
        indic_mass = sum(float(lang_probs.get(c, 0.0)) for c in indic_family)
        expected_indic = [lang for lang in self.expected_languages if lang in indic_family]
        if expected_indic and float(lang_probs.get("en", 0.0)) < 0.12 and indic_mass >= 0.15:
            target_indic = max(expected_indic, key=lambda lang: expected_probs.get(lang, 0.0))
            expected_probs[target_indic] = round(max(expected_probs[target_indic], indic_mass), 4)

        best_expected = max(expected_probs, key=lambda k: expected_probs[k])
        best_prob = expected_probs[best_expected]
        active_prob = expected_probs.get(self.active_language, 0.0)

        unexpected_items = [
            (prob, lang) for lang, prob in lang_probs.items() if lang not in self.expected_languages
        ]
        best_unexp_prob, best_unexp_lang = max(unexpected_items) if unexpected_items else (0.0, "")

        # Require either noticeable probability margin or high absolute confidence to switch
        switched = False
        held = False
        if best_expected != self.active_language:
            if best_prob >= active_prob + self.hysteresis_margin or best_prob >= 0.55:
                self.active_language = best_expected
                switched = True
            else:
                held = True

        # If all expected probabilities are tiny (<0.05), fall back to primary_language
        if max(expected_probs.values()) < 0.05:
            self.active_language = self.primary_language
            held = True

        return self.active_language, {
            "mode": "constrained_multi",
            "selected": self.active_language,
            "expected_probs": expected_probs,
            "best_unexpected_lang": best_unexp_lang,
            "best_unexpected_prob": round(float(best_unexp_prob), 4),
            "switched": switched,
            "hysteresis_held": held,
        }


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
    requested_lang: str = "en",
    *,
    expected_languages: list[str] | None = None,
    constraint_mode: str = "single",
) -> tuple[str, float, bool, bool, dict]:
    """Return (resolved_lang, calibrated_prob, language_uncertain, code_switched, unexpected_info)."""
    script_info = analyze_scripts(text)
    code_switched = bool(script_info["code_switched"])
    dominant = script_info["dominant_script"]

    effective_constraint = constraint_mode
    if expected_languages is None and requested_lang == "auto" and constraint_mode == "single":
        effective_constraint = "unrestricted"
    effective_expected = (
        expected_languages
        if expected_languages is not None
        else ([requested_lang] if requested_lang != "auto" else ["en", "te"])
    )

    unexpected_info = detect_unexpected_scripts(
        text,
        expected_languages=effective_expected,
        constraint_mode=effective_constraint,
    )

    resolved = detected_lang or "en"
    if effective_constraint == "single" and requested_lang != "auto":
        resolved = requested_lang
    elif requested_lang != "auto" and not code_switched and not unexpected_info["unexpected"]:
        resolved = requested_lang

    uncertain = False
    if model_prob < 0.60 or unexpected_info["unexpected"]:
        uncertain = True

    if dominant in {"te", "hi", "ta"} and resolved == "en" and not code_switched:
        if effective_constraint == "unrestricted" or dominant in effective_expected:
            resolved = dominant
        uncertain = True

    return resolved, round(float(model_prob), 3), uncertain, code_switched, unexpected_info


_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("phone", re.compile(r"(?:\+?\d[\d\-\s]{7,13}\d)")),
    (
        "money",
        re.compile(
            r"(?:[₹$€£]\s?\d[\d,]*(?:\.\d+)?(?:\s?(?:k|m|b|lakhs?|crores?))?|\b\d[\d,]*(?:\.\d+)?\s*(?:rupees|inr|usd|dollars?|lakhs?|crores?)\b)",
            re.IGNORECASE,
        ),
    ),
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
        re.compile(r"\b\d[\d,]*(?:\.\d+)?\s*(?:%|percent|k|m|gb|ms|hz)?\b", re.IGNORECASE),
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
