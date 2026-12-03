"""Retrieval quality benchmark for Speakify multilingual Conversation AI (MRR@k and Recall@k)."""

from __future__ import annotations

from app.intelligence.rag import semantic_retrieve


def evaluate_retrieval_quality(
    records: list[dict],
    queries: list[dict],
    *,
    top_k: int = 5,
) -> dict:
    """Compute Recall@k and MRR@k over a labeled query suite."""
    if not queries:
        return {"recall_at_k": 0.0, "mrr_at_k": 0.0, "query_count": 0, "per_query": []}

    rr_sum = 0.0
    hits = 0
    details: list[dict] = []
    backend_used = "unknown"

    for q in queries:
        expected_ids = set(q.get("expected_segment_ids", []))
        results, backend_used = semantic_retrieve(q["query"], records, top_k=top_k)
        returned_ids = [r.segment_id for r in results]

        rank = None
        for idx, rid in enumerate(returned_ids, start=1):
            if rid in expected_ids:
                rank = idx
                break

        if rank is not None:
            hits += 1
            rr_sum += 1.0 / rank

        details.append(
            {
                "query": q["query"],
                "hit": rank is not None,
                "first_relevant_rank": rank,
                "returned_ids": returned_ids,
            }
        )

    n = len(queries)
    return {
        "embedding_backend": backend_used,
        "top_k": top_k,
        "query_count": n,
        "recall_at_k": round(hits / n, 3),
        "mrr_at_k": round(rr_sum / n, 3),
        "per_query": details,
    }


def evaluate_default_bilingual_suite() -> dict:
    """Run a reproducible Telugu-English + decision + deadline retrieval quality suite."""
    corpus = [
        {
            "id": "b1",
            "session_id": "eval-1",
            "session_title": "Project Review",
            "speaker_label": "Arjun",
            "start_time": 12.0,
            "end_time": 18.0,
            "language": "te",
            "text": "The demo is on Friday. వీడియో నేను గురువారం సాయంత్రానికి పంపిస్తాను.",
        },
        {
            "id": "b2",
            "session_id": "eval-1",
            "session_title": "Project Review",
            "speaker_label": "Priya",
            "start_time": 24.0,
            "end_time": 30.0,
            "language": "en",
            "text": "We decided to freeze the API schema before Tuesday at 5 PM.",
        },
        {
            "id": "b3",
            "session_id": "eval-1",
            "session_title": "Project Review",
            "speaker_label": "Tejas",
            "start_time": 35.0,
            "end_time": 42.0,
            "language": "en",
            "text": "Cloud server cost must stay under ₹0 because we run Whisper locally.",
        },
    ]
    queries = [
        {"query": "When will the video be sent in Telugu?", "expected_segment_ids": ["b1"]},
        {"query": "What was decided about the API schema deadline?", "expected_segment_ids": ["b2"]},
        {"query": "What did Tejas say about server cost?", "expected_segment_ids": ["b3"]},
    ]
    return evaluate_retrieval_quality(corpus, queries, top_k=3)
