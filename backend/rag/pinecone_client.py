"""
Pinecone client for hybrid (dense + sparse) vector storage.

The index uses metric="dotproduct", which is required by Pinecone for
indexes that combine a dense vector with a sparse vector on the same
record. All async I/O goes through AsyncPinecone / AsyncIndex so this
module fits naturally into the rest of the (fully async) backend.

This module never touches MongoDB or GridFS: it only knows about vector
IDs, embeddings, and metadata dicts handed to it by rag/retrieval.py and
rag/rag.py.
"""

from __future__ import annotations

from typing import Any

from pinecone import AsyncPinecone, ServerlessSpec

from config import settings
from core.exceptions import VectorStoreError
from rag.resilience import CallFailed, call_with_retry

_pc: AsyncPinecone | None = None

# Per-attempt timeout and retry budget for calls to Pinecone. Kept as
# module constants here (rather than in config/settings) since these are
# internal resilience knobs for this module, not product configuration.
_VECTOR_TIMEOUT_SECONDS = 30.0
_VECTOR_MAX_ATTEMPTS = 3
_VECTOR_BASE_DELAY_SECONDS = 2.0


def _get_client() -> AsyncPinecone:
    global _pc
    if _pc is None:
        _pc = AsyncPinecone(api_key=settings.pinecone_api_key)
    return _pc


async def ensure_index_exists() -> None:
    """
    Create the hybrid Pinecone index if it doesn't already exist.

    Safe to call on every app startup: it's a no-op once the index has
    been created. dotproduct is required for hybrid dense+sparse search.
    """

    pc = _get_client()

    async def call():
        exists = await pc.has_index(settings.pinecone_index_name)

        if not exists:
            await pc.create_index(
                name=settings.pinecone_index_name,
                dimension=settings.gemini_embedding_dimensions,
                metric="dotproduct",
                spec=ServerlessSpec(
                    cloud=settings.pinecone_cloud,
                    region=settings.pinecone_region,
                ),
            )

    try:
        await call_with_retry(
            call,
            stage="PINECONE_ENSURE_INDEX",
            attempts=_VECTOR_MAX_ATTEMPTS,
            timeout_seconds=_VECTOR_TIMEOUT_SECONDS,
            base_delay_seconds=_VECTOR_BASE_DELAY_SECONDS,
            context=f"index={settings.pinecone_index_name}",
        )
    except CallFailed as failed:
        raise VectorStoreError(
            f"[PINECONE_ENSURE_INDEX:{failed.reason}] Failed to ensure "
            f"Pinecone index exists after {failed.attempts_made} "
            f"attempt(s): {failed.original}"
        ) from failed


async def upsert_chunks(
    vectors: list[dict[str, Any]],
    namespace: str = "",
) -> int:
    """
    Upsert a batch of hybrid vectors.

    Each item in `vectors` is expected to have the shape:
        {
            "id": str,
            "values": list[float],           # dense embedding
            "sparse_values": {"indices": [...], "values": [...]},
            "metadata": {...},
        }

    Returns the number of vectors upserted.
    """

    if not vectors:
        return 0

    pc = _get_client()
    total_upserted = 0

    for i in range(0, len(vectors), 100):
        batch = vectors[i:i + 100]

        async def call(batch=batch):
            # A fresh index context is opened on every attempt
            # (including retries), rather than sharing one across the
            # whole loop, so a failed/half-closed connection from a
            # previous attempt is never reused.
            async with _index_ctx(pc) as index:
                return await index.upsert(vectors=batch, namespace=namespace)

        try:
            response = await call_with_retry(
                call,
                stage="PINECONE_UPSERT",
                attempts=_VECTOR_MAX_ATTEMPTS,
                timeout_seconds=_VECTOR_TIMEOUT_SECONDS,
                base_delay_seconds=_VECTOR_BASE_DELAY_SECONDS,
                context=f"batch_start={i} batch_size={len(batch)} total_vectors={len(vectors)}",
            )
        except CallFailed as failed:
            raise VectorStoreError(
                f"[PINECONE_UPSERT:{failed.reason}] Failed to upsert vectors "
                f"(batch starting at {i}, size {len(batch)}, of "
                f"{len(vectors)} total) after {failed.attempts_made} "
                f"attempt(s): {failed.original}"
            ) from failed

        total_upserted += response.upserted_count

    return total_upserted


async def query_hybrid(
    dense_vector: list[float],
    sparse_vector: dict[str, list],
    top_k: int,
    owner_id: str,
    document_ids: list[str] | None = None,
    namespace: str = "",
) -> list[dict[str, Any]]:
    """
    Run a hybrid (dense + sparse) query, scoped to the given owner and
    optionally restricted to a set of document IDs.

    Returns a list of match dicts: {"id", "score", "metadata"}.
    """

    pc = _get_client()

    filter_: dict[str, Any] = {"owner_id": {"$eq": owner_id}}

    if document_ids:
        filter_["document_id"] = {"$in": document_ids}

    async def call():
        async with _index_ctx(pc) as index:
            return await index.query(
                top_k=top_k,
                vector=dense_vector,
                sparse_vector=sparse_vector,
                namespace=namespace,
                filter=filter_,
                include_metadata=True,
            )

    try:
        response = await call_with_retry(
            call,
            stage="PINECONE_QUERY",
            attempts=_VECTOR_MAX_ATTEMPTS,
            timeout_seconds=_VECTOR_TIMEOUT_SECONDS,
            base_delay_seconds=_VECTOR_BASE_DELAY_SECONDS,
            context=f"top_k={top_k} owner_id={owner_id}",
        )
    except CallFailed as failed:
        raise VectorStoreError(
            f"[PINECONE_QUERY:{failed.reason}] Failed to query Pinecone "
            f"after {failed.attempts_made} attempt(s): {failed.original}"
        ) from failed

    return [
        {"id": match.id, "score": match.score, "metadata": match.metadata or {}}
        for match in response.matches
    ]


async def delete_document_vectors(
    document_id: str,
    owner_id: str,
    namespace: str = "",
) -> None:
    """
    Delete every vector belonging to a specific document, scoped to its
    owner so one user can never delete another user's vectors.
    """

    pc = _get_client()

    async def call():
        async with _index_ctx(pc) as index:
            await index.delete(
                filter={
                    "document_id": {"$eq": document_id},
                    "owner_id": {"$eq": owner_id},
                },
                namespace=namespace,
            )

    try:
        await call_with_retry(
            call,
            stage="PINECONE_DELETE",
            attempts=_VECTOR_MAX_ATTEMPTS,
            timeout_seconds=_VECTOR_TIMEOUT_SECONDS,
            base_delay_seconds=_VECTOR_BASE_DELAY_SECONDS,
            context=f"document_id={document_id} owner_id={owner_id}",
        )
    except CallFailed as failed:
        raise VectorStoreError(
            f"[PINECONE_DELETE:{failed.reason}] Failed to delete document "
            f"vectors after {failed.attempts_made} attempt(s): {failed.original}"
        ) from failed


def _index_ctx(pc: AsyncPinecone) -> "_IndexContext":
    """
    Open the configured index as an async context manager. Kept as a
    small helper so every call site shares identical error handling and
    doesn't repeat the `pc.index(name=...)` await-then-context dance.
    """

    return _IndexContext(pc)


class _IndexContext:
    def __init__(self, pc: AsyncPinecone) -> None:
        self._pc = pc
        self._index = None

    async def __aenter__(self):
        self._index = await self._pc.index(name=settings.pinecone_index_name)
        return self._index

    async def __aexit__(self, *exc_info) -> None:
        if self._index is not None:
            await self._index.close()