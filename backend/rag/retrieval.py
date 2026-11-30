"""
Retrieval orchestration: embed the query, run hybrid (dense + BM25)
search against Pinecone, then optionally rerank the results.

Vector storage convention (see rag/rag.py for the ingestion side that
writes these): each Pinecone vector's metadata carries everything needed
to reconstruct a RetrievedChunk without a second database round-trip —
owner_id, document_id, document_title, chunk_index, page_number, heading,
section_path, and the chunk text itself.
"""

from __future__ import annotations

from config import settings
from rag import gemini, hybrid_search, pinecone_client, reranking
from schemas.ragschemas import ChunkMetadata, RetrievedChunk


async def retrieve(
    query: str,
    owner_id: str,
    document_ids: list[str] | None,
    top_k: int | None = None,
    rerank_top_k: int | None = None,
) -> list[RetrievedChunk]:
    """
    Run the full retrieval pipeline for a single query and return the
    final, ranked list of chunks to ground the answer on.
    """

    top_k = top_k or settings.retrieval_top_k
    rerank_top_k = rerank_top_k or settings.rerank_top_k

    dense_vector = await gemini.embed_query(query)

    # --- Hybrid search (BM25) temporarily disabled ----------------------
    # See rag/rag.py for why. Falling back to pure dense (semantic) query:
    # no sparse vector is computed or sent to Pinecone.
    #
    # To re-enable, uncomment the three lines below and pass
    # dense_vector=scaled_dense, sparse_vector=scaled_sparse to
    # query_hybrid instead of the dense-only call that follows.
    # sparse_vector = hybrid_search.encode_query(query)
    # scaled_dense, scaled_sparse = hybrid_search.weight_sparse_dense(
    #     dense_vector, sparse_vector
    # )
    # -----------------------------------------------------------------

    matches = await pinecone_client.query_hybrid(
        dense_vector=dense_vector,
        sparse_vector=None,
        top_k=top_k,
        owner_id=owner_id,
        document_ids=document_ids,
    )

    if not matches:
        return []

    candidates = [
        {
            "chunk_id": match["id"],
            "text": match["metadata"].get("text", ""),
            "hybrid_score": match["score"],
            "metadata": match["metadata"],
        }
        for match in matches
    ]

    reranked = reranking.rerank(query, candidates, top_k=rerank_top_k)

    return [_to_retrieved_chunk(candidate) for candidate in reranked]


def _to_retrieved_chunk(candidate: dict) -> RetrievedChunk:
    metadata = candidate["metadata"]

    chunk_metadata = ChunkMetadata(
        document_id=metadata.get("document_id", ""),
        chunk_index=metadata.get("chunk_index", 0),
        page_number=metadata.get("page_number"),
        heading=metadata.get("heading"),
        section_path=metadata.get("section_path"),
    )

    return RetrievedChunk(
        chunk_id=candidate["chunk_id"],
        text=candidate["text"],
        score=candidate.get("rerank_score", candidate["hybrid_score"]),
        dense_score=None,
        sparse_score=None,
        rerank_score=candidate.get("rerank_score"),
        metadata=chunk_metadata,
    )
