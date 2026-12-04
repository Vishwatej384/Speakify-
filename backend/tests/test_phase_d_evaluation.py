"""Phase D tests: V2 benchmarking metrics, overlap precision/recall, and Fast/Balanced/Precision ablation."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from app.analytics.benchmark import compute_overlap_precision_recall


def test_overlap_precision_recall() -> None:
    perfect = compute_overlap_precision_recall([(1.0, 2.0), (5.0, 6.0)], [(1.0, 2.0), (5.0, 6.0)])
    assert perfect["precision"] == 1.0
    assert perfect["recall"] == 1.0

    partial = compute_overlap_precision_recall([(1.0, 3.0)], [(1.0, 2.0), (4.0, 5.0)])
    assert 0.3 <= partial["precision"] <= 0.7
    assert 0.3 <= partial["recall"] <= 0.7


def test_fast_vs_balanced_vs_precision_experiment_and_v2_metrics(client: TestClient) -> None:
    uid = uuid.uuid4().hex[:8]
    signup = client.post(
        "/api/auth/signup",
        json={
            "email": f"pd_{uid}@speakify.local",
            "username": f"pduser_{uid}",
            "password": "StrongPassword123!",
            "full_name": "Phase D Evaluator",
        },
    )
    assert signup.status_code == 201
    headers = {"Authorization": f"Bearer {signup.json()['access_token']}"}

    resp = client.post(
        "/api/analytics/run-experiment",
        headers=headers,
        json={"experiment_type": "fast_vs_balanced_vs_precision", "noise_snr_db": 10.0},
    )
    assert resp.status_code == 200
    runs = resp.json()["runs"]
    assert len(runs) == 3
    for r in runs:
        assert r["is_synthetic_fixture"] is True
        m = r["metrics"]
        assert "wrong_language_rate" in m
        assert "unexpected_script_rate" in m
        assert "hallucinations_filtered" in m
        assert m["evaluation_split"] == "synthetic_held_out"
