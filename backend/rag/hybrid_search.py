"""
Hybrid search support: BM25 sparse vector encoding (pretrained defaults,
no per-corpus fitting) plus alpha-weighting of dense and sparse vectors
before they're sent to Pinecone.

Pinecone recommends weighting query-side vectors (not the stored document
vectors) so a single alpha can be tuned per-query without re-encoding the
whole corpus. Both scaled vectors are then combined server-side by
Pinecone's dotproduct metric during `query_hybrid`.
"""

from __future__ import annotations

from pinecone_text.sparse import BM25Encoder

from config import settings

_encoder: BM25Encoder | None = None


def _get_encoder() -> BM25Encoder:
    """
    Lazily load the pretrained BM25 encoder.

    `BM25Encoder.default()` fetches its pretrained document-frequency
    parameters (fit on MS MARCO) from a remote URL the first time it's
    called, then keeps them in memory for the lifetime of the process.
    Per the project's scope decision, no per-corpus fitting is performed.
    """

    global _encoder
    if _encoder is None:
        _encoder = BM25Encoder.default()
    return _encoder


def encode_documents(texts: list[str]) -> list[dict[str, list]]:
    """
    Encode a batch of chunk texts into BM25 sparse vectors, ready to be
    attached as `sparse_values` on a Pinecone upsert.
    """

    if not texts:
        return []

    encoder = _get_encoder()
    encoded = encoder.encode_documents(texts)

    # encode_documents returns a single dict when given a single string;
    # normalize to a list either way.
    if isinstance(encoded, dict):
        encoded = [encoded]

    return [dict(vector) for vector in encoded]


def encode_query(text: str) -> dict[str, list]:
    """
    Encode a single query into a BM25 sparse vector.
    """

    encoder = _get_encoder()
    return dict(encoder.encode_queries(text))


def weight_sparse_dense(
    dense_vector: list[float],
    sparse_vector: dict[str, list],
    alpha: float | None = None,
) -> tuple[list[float], dict[str, list]]:
    """
    Scale a dense/sparse query vector pair by alpha before querying
    Pinecone, per Pinecone's hybrid search guidance:

        dense'  = alpha * dense
        sparse' = (1 - alpha) * sparse

    alpha=1.0 is pure dense (semantic) search, alpha=0.0 is pure sparse
    (keyword) search. Defaults to settings.hybrid_alpha.
    """

    if alpha is None:
        alpha = settings.hybrid_alpha

    alpha = max(0.0, min(1.0, alpha))

    scaled_dense = [v * alpha for v in dense_vector]

    scaled_sparse = {
        "indices": list(sparse_vector.get("indices", [])),
        "values": [v * (1 - alpha) for v in sparse_vector.get("values", [])],
    }

    return scaled_dense, scaled_sparse
