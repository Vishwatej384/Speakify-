"""Transcript stabilization and overlapping-buffer deduplication."""

from __future__ import annotations

import re
from dataclasses import dataclass

from rapidfuzz import fuzz


def _norm_token(token: str) -> str:
    cleaned = token.lower().replace(".", "")
    cleaned = re.sub(r"^(pm|am)$", r"\1", cleaned)
    return re.sub(r"[^\w\u0C00-\u0C7F\u0900-\u097F\u0B80-\u0BFF]+", "", cleaned)


def _normalize_for_compare(tokens: list[str]) -> list[str]:
    """Normalize split compounds like '4 p.m.' / '4pm' and 'back end' / 'backend'."""
    joined = " ".join(_norm_token(t) for t in tokens if _norm_token(t))
    joined = re.sub(r"\b(\d+)\s+(pm|am)\b", r"\1\2", joined)
    joined = joined.replace("back end", "backend")
    return joined.split()


@dataclass
class StabilizationResult:
    """Result of deduplicating and stabilizing an incoming ASR hypothesis."""

    emitted_text: str
    is_duplicate: bool
    overlap_tokens_trimmed: int


class TranscriptStabilizer:
    """Prevents duplicate text across overlapping audio buffers and stabilizes live captions."""

    def __init__(self, max_history_tokens: int = 40) -> None:
        self.max_history_tokens = max_history_tokens
        self._committed_tokens: list[str] = []
        self._committed_norm: list[str] = []
        self._last_partial: str = ""

    def reset(self) -> None:
        self._committed_tokens.clear()
        self._committed_norm.clear()
        self._last_partial = ""

    def stabilize_partial(self, hypothesis: str) -> str:
        """Trim already-committed prefix from a partial hypothesis without advancing state."""
        cleaned = " ".join(hypothesis.strip().split())
        if not cleaned:
            return ""
        trimmed, _ = self._trim_overlap(cleaned)
        if not trimmed:
            return ""
        self._last_partial = trimmed
        return trimmed

    def commit_final(self, text: str) -> StabilizationResult:
        """Deduplicate a finalized segment against recent committed tail and update state."""
        cleaned = " ".join(text.strip().split())
        if not cleaned:
            return StabilizationResult(emitted_text="", is_duplicate=True, overlap_tokens_trimmed=0)

        trimmed, overlap_count = self._trim_overlap(cleaned)
        if not trimmed:
            return StabilizationResult(
                emitted_text="",
                is_duplicate=True,
                overlap_tokens_trimmed=overlap_count,
            )

        # Reject near-exact repetition of the last 12 committed tokens
        tail_str = " ".join(self._committed_tokens[-12:])
        if tail_str and fuzz.ratio(trimmed.lower(), tail_str.lower()) >= 92.0:
            return StabilizationResult(
                emitted_text="",
                is_duplicate=True,
                overlap_tokens_trimmed=len(trimmed.split()),
            )

        new_tokens = trimmed.split()
        self._committed_tokens.extend(new_tokens)
        self._committed_norm.extend(_norm_token(t) for t in new_tokens)
        if len(self._committed_tokens) > self.max_history_tokens:
            excess = len(self._committed_tokens) - self.max_history_tokens
            self._committed_tokens = self._committed_tokens[excess:]
            self._committed_norm = self._committed_norm[excess:]

        self._last_partial = ""
        return StabilizationResult(
            emitted_text=trimmed,
            is_duplicate=False,
            overlap_tokens_trimmed=overlap_count,
        )

    def _trim_overlap(self, candidate: str) -> tuple[str, int]:
        tokens = candidate.split()
        norm_tokens = [_norm_token(t) for t in tokens]
        if not self._committed_norm or not norm_tokens:
            return candidate, 0

        max_k = min(len(self._committed_norm), len(norm_tokens), 20)
        best_k = 0
        for k in range(max_k, 0, -1):
            tail = self._committed_norm[-k:]
            head = norm_tokens[:k]
            if tail == head:
                best_k = k
                break
            if k >= 2:
                tail_str = " ".join(_normalize_for_compare(tail))
                head_str = " ".join(_normalize_for_compare(head))
                if tail_str == head_str or (len(tail_str) >= 8 and fuzz.ratio(tail_str, head_str) >= 90.0):
                    best_k = k
                    break

        if best_k == len(tokens):
            return "", best_k
        return " ".join(tokens[best_k:]), best_k

    def context_prompt(self, max_tokens: int = 14) -> str:
        """Return recent committed tokens for ASR condition-on-previous prompt."""
        return " ".join(self._committed_tokens[-max_tokens:])
