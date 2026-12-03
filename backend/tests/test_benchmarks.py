"""Tests for WER, CER, critical info accuracy, and DER benchmark metrics."""

from __future__ import annotations

from app.analytics.benchmark import compute_critical_info_accuracy, compute_der, compute_wer_cer


def test_wer_cer_exact_and_substitution() -> None:
    wer_exact, cer_exact = compute_wer_cer("The demo is on Friday", "the demo is on friday")
    assert wer_exact == 0.0
    assert cer_exact == 0.0

    wer_err, cer_err = compute_wer_cer("The demo is on Friday", "The demo is on Monday")
    assert 0.15 <= wer_err <= 0.25
    assert cer_err > 0.0


def test_critical_info_accuracy() -> None:
    ref = "Tejas call 9876543210 on Friday at 5:00 PM"
    hyp_good = "Tejas call 9876543210 on Friday at 5:00 PM"
    hyp_missing = "Tejas call someone sometime"
    assert compute_critical_info_accuracy(ref, hyp_good) == 1.0
    assert compute_critical_info_accuracy(ref, hyp_missing) < 0.5


def test_der_calculation() -> None:
    ref_turns = [(0.0, 2.0, "Speaker 1"), (2.0, 4.0, "Speaker 2")]
    pred_good = [(0.0, 2.0, "Speaker A"), (2.0, 4.0, "Speaker B")]
    pred_bad = [(0.0, 4.0, "Speaker A")]
    assert compute_der(ref_turns, pred_good) == 0.0
    assert compute_der(ref_turns, pred_bad) == 0.5
