"""
Reranking via the Hugging Face Inference API (hosted, no local model
execution).

Reranker availability on Hugging Face's free serverless Inference API
varies per model and can change over time, so this module treats
reranking as strictly optional: any failure (timeout, model not
deployed, malformed response) falls back to returning the candidates in
their original hybrid-search order, unchanged. Retrieval quality
degrades gracefully rather than the request failing outright.

Default model is BAAI/bge-reranker-v2-m3, confirmed working against
hf-inference with this exact request/response shape. Other reranker
models (e.g. mixedbread-ai/mxbai-rerank-base-v1) may return "Model not
supported by provider hf-inference" even with an identical request,
since hf-inference only serves a subset of reranker models at any given
time; BAAI/bge-reranker-base is a working alternative if this one is
ever pulled.

Request/response shape:
    POST https://router.huggingface.co/hf-inference/models/{model}
    {"inputs": [{"text": query, "text_pair": candidate_text}, ...]}
returns one classification-style result per pair, observed as a
singly-nested list (e.g. [[{"label": "LABEL_0", "score": 0.99}], ...]),
from which the first/top label's score is used as the relevance score.
"""

from __future__ import annotations

import requests

from config import settings

_HF_ROUTER_URL = "https://router.huggingface.co/hf-inference/models/{model}"


def rerank(
    query: str,
    candidates: list[dict],
    top_k: int,
    text_key: str = "text",
) -> list[dict]:
    """
    Rerank `candidates` (a list of dicts, each containing at least
    `text_key`) against `query`, returning the top_k candidates sorted by
    reranker score, each with a `rerank_score` key added.

    Falls back to the first `top_k` candidates in their existing order
    (i.e. the hybrid search order) if the reranker call fails for any
    reason.
    """

    if not candidates:
        return []

    try:
        scores = _score_pairs(query, [c[text_key] for c in candidates])
    except Exception:
        return candidates[:top_k]

    if len(scores) != len(candidates):
        # Response shape didn't match what we sent; don't trust partial
        # or misaligned scores.
        return candidates[:top_k]

    scored = [
        {**candidate, "rerank_score": score}
        for candidate, score in zip(candidates, scores)
    ]

    scored.sort(key=lambda c: c["rerank_score"], reverse=True)

    return scored[:top_k]


def _score_pairs(query: str, texts: list[str]) -> list[float]:
    url = _HF_ROUTER_URL.format(model=settings.hf_reranker_model)

    response = requests.post(
        url,
        headers={"Authorization": f"Bearer {settings.huggingface_api_key}"},
        json={
            "inputs": [
                {"text": query, "text_pair": text}
                for text in texts
            ]
        },
        timeout=settings.reranker_timeout_seconds,
    )
    response.raise_for_status()

    payload = response.json()

    # Observed shape for a batch of N pairs is a single outer list
    # containing one inner list with N per-pair results, e.g. for 2
    # pairs: [[{"label": ..., "score": ...}, {"label": ..., "score": ...}]]
    # -- not one inner list per pair. Unwrap that one extra layer before
    # reading scores, so batches of more than one candidate aren't
    # silently truncated to a single score.
    if len(payload) == 1 and isinstance(payload[0], list) and len(payload[0]) == len(texts):
        results = payload[0]
    else:
        results = payload

    return [_extract_relevance_score(item) for item in results]


def _extract_relevance_score(item) -> float:
    """
    A text-classification response for one pair is typically a list of
    {"label": ..., "score": ...} dicts (one per class). Reranker models
    are usually single-label regressors exposed as one class, so the
    first entry's score is used. If the shape differs from what's
    expected, this raises, which the caller in `rerank()` treats as a
    reranking failure and falls back accordingly.
    """

    if isinstance(item, list):
        item = item[0]

    return float(item["score"])