"""
RAGPipeline: the single entry point the rest of the backend imports from.

Two public operations:
  - ingest_document(...): chunk a document, embed it, store it in Pinecone.
  - ask(...): answer a question against one or more ingested documents.

Everything else in backend/rag/ is composed together here. This module
still never talks to MongoDB/GridFS directly — the raw file bytes and
document title it needs are handed in by the caller (document_service.py
for ingestion, chat_service.py for asking), which already own the
existing repository objects. This keeps the RAG package storage-agnostic
per the project's architecture, while still using the existing
repository/service layer for all persistence.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from config import settings
from core.exceptions import AnswerGenerationError, InvalidDocumentError, UnsupportedFileFormatError
from rag import chunking, citations, gemini, hybrid_search, memory, pinecone_client, prompt_context, retrieval
from schemas.ragschemas import ChatMessage, Citation, RetrievedChunk

logger = logging.getLogger(__name__)

# How much extracted text (in characters) to send Gemini when generating
# a document's summary + keywords. Most documents front-load what
# they're actually about in their first section, so walking the chunks
# in document order and stopping once this budget is used gives a
# representative sample without the request growing with document size.
_OVERVIEW_EXCERPT_CHAR_LIMIT = 6000


@dataclass
class IngestionResult:
    chunk_count: int
    page_count: int | None
    summary: str | None = None
    keywords: list[str] = field(default_factory=list)


@dataclass
class AskResult:
    answer: str
    citations: list[Citation]
    is_answerable: bool
    confidence: float
    resolved_query: str


def _build_overview_excerpt(chunks: list[chunking.Chunk]) -> str:
    """
    Build a bounded excerpt of a document's extracted text to summarize,
    instead of sending the whole document to Gemini (which would make
    the request grow -- and risk the same kind of size problem the
    embedding call already guards against -- with document size).
    """

    parts: list[str] = []
    total_chars = 0

    for chunk in chunks:
        piece = f"{chunk.heading}\n{chunk.text}" if chunk.heading else chunk.text
        parts.append(piece)
        total_chars += len(piece)

        if total_chars >= _OVERVIEW_EXCERPT_CHAR_LIMIT:
            break

    return "\n\n".join(parts)[:_OVERVIEW_EXCERPT_CHAR_LIMIT]


class RAGPipeline:

    async def ingest_document(
        self,
        document_id: str,
        owner_id: str,
        file_bytes: bytes,
        filename: str,
        mime_type: str | None,
        on_progress=None,
    ) -> IngestionResult:
        """
        Extract, chunk, embed, and store a document's content.

        `on_progress`, if given, is an async callable
        `on_progress(step: str, progress: int) -> None` that the caller
        (document_service.py, via BackgroundTasks) can use to update the
        document's `processing` sub-document in MongoDB. This module
        only calls it; it never writes to MongoDB itself.
        """

        async def report(step: str, progress: int) -> None:
            if on_progress is not None:
                await on_progress(step, progress)

        # Each stage below is wrapped in its own try/except whose job is
        # to (a) log a clear, stage-labeled line (with the full
        # traceback) and (b) make sure whatever gets raised carries a
        # short, human-readable reason in its message, not just a raw
        # SDK/library exception. That message is what document_service.py
        # stores as processing.error when it catches this and marks the
        # document FAILED (that catching behaviour itself is unchanged),
        # so the reason a document failed is visible on the document
        # itself, not just buried in Render logs.
        #
        # EXTRACTING/CHUNKING failures (a corrupt or unreadable file) are
        # re-raised as InvalidDocumentError with a short label. EMBEDDING
        # and INDEXING failures are already raised as clearly-labeled
        # EmbeddingGenerationError / VectorStoreError by gemini.py and
        # pinecone_client.py respectively (including a per-attempt
        # timeout and a few retries for temporary failures like rate
        # limits), so those two stages just log and re-raise unchanged.

        try:
            await report("extracting", 5)
            blocks = chunking.extract_blocks(file_bytes, filename, mime_type)
        except UnsupportedFileFormatError:
            # Already a clear, labeled error (unsupported file type) --
            # just log and pass it through unchanged.
            logger.exception(
                "Ingestion failed at EXTRACTING | document_id=%s owner_id=%s filename=%s",
                document_id, owner_id, filename,
            )
            raise
        except Exception as exc:
            logger.exception(
                "Ingestion failed at EXTRACTING | document_id=%s owner_id=%s filename=%s",
                document_id, owner_id, filename,
            )
            raise InvalidDocumentError(
                f"[EXTRACTING:PARSE_ERROR] Could not read '{filename}' "
                f"({mime_type or 'unknown type'}): {exc}"
            ) from exc

        try:
            await report("chunking", 20)
            chunks = chunking.chunk_blocks(
                blocks,
                chunk_size_tokens=settings.chunk_size_tokens,
                chunk_overlap_tokens=settings.chunk_overlap_tokens,
            )
        except Exception as exc:
            logger.exception(
                "Ingestion failed at CHUNKING | document_id=%s owner_id=%s filename=%s",
                document_id, owner_id, filename,
            )
            raise InvalidDocumentError(
                f"[CHUNKING:PARSE_ERROR] Could not chunk '{filename}': {exc}"
            ) from exc

        if not chunks:
            await report("completed", 100)
            return IngestionResult(chunk_count=0, page_count=None)

        total_chars = sum(len(c.text) for c in chunks)
        logger.info(
            "Embedding %d chunk(s) (~%d chars) | document_id=%s owner_id=%s",
            len(chunks), total_chars, document_id, owner_id,
        )

        try:
            await report("embedding", 40)
            dense_vectors = await gemini.embed_documents([c.text for c in chunks])
        except Exception:
            logger.exception(
                "Ingestion failed at EMBEDDING | document_id=%s owner_id=%s chunk_count=%d",
                document_id, owner_id, len(chunks),
            )
            raise

        try:
            await report("indexing", 70)

            # --- Hybrid search (BM25) temporarily disabled -----------------
            # Loading the pretrained BM25/NLTK data on first use pushed memory
            # past Render's free-tier 512 MB limit and crash-looped the
            # service. Falling back to dense-only (semantic) indexing: no
            # sparse vector is computed or stored.
            #
            # To re-enable, uncomment the line below and the "sparse_values"
            # field a few lines down.
            # sparse_vectors = hybrid_search.encode_documents([c.text for c in chunks])
            sparse_vectors = [None] * len(chunks)
            # -----------------------------------------------------------------

            vectors = []
            page_numbers: list[int] = []

            for chunk, dense, sparse in zip(chunks, dense_vectors, sparse_vectors):
                if chunk.page_number is not None:
                    page_numbers.append(chunk.page_number)

                metadata = {
                    "owner_id": owner_id,
                    "document_id": document_id,
                    "chunk_index": chunk.chunk_index,
                    "heading": chunk.heading or "",
                    "section_path": chunk.section_path or "",
                    "text": chunk.text,
                }

                # Pinecone rejects a metadata field whose value is null —
                # the whole upsert batch comes back as a 400 Bad Request,
                # with no indication of which field caused it. PDF chunks
                # always have a real page number, but DOCX/TXT chunks
                # never do (those formats have no concept of a "page"), so
                # chunk.page_number is None for every chunk from those two
                # formats. The key is only added when there's an actual
                # value; retrieval.py already reads this back with
                # metadata.get("page_number"), which safely returns None
                # when the key is simply absent, so nothing downstream
                # needs to change.
                if chunk.page_number is not None:
                    metadata["page_number"] = chunk.page_number

                vector = {
                    "id": f"{document_id}:{chunk.chunk_index}",
                    "values": dense,
                    # "sparse_values": sparse,  # hybrid search disabled, see above
                    "metadata": metadata,
                }
                vectors.append(vector)

            await pinecone_client.ensure_index_exists()
            await pinecone_client.upsert_chunks(vectors)
        except Exception:
            logger.exception(
                "Ingestion failed at INDEXING | document_id=%s owner_id=%s chunk_count=%d",
                document_id, owner_id, len(chunks),
            )
            raise

        # Best-effort summary + keywords for the document details screen.
        # Deliberately placed last and wrapped so it can never fail the
        # ingestion: the document still becomes Ready on schedule even if
        # this is slow, errors out, or Gemini is temporarily unavailable
        # -- it just ends up without an overview that one time.
        # generate_document_overview() already catches its own failures
        # and returns None; the except below is an extra safety net in
        # case something unexpected still slips through.
        await report("summarizing", 90)

        try:
            overview = await gemini.generate_document_overview(
                _build_overview_excerpt(chunks)
            )
        except Exception:
            logger.exception(
                "DOCUMENT_OVERVIEW unexpectedly raised | document_id=%s owner_id=%s",
                document_id, owner_id,
            )
            overview = None

        await report("completed", 100)

        return IngestionResult(
            chunk_count=len(chunks),
            page_count=max(page_numbers) if page_numbers else None,
            summary=overview.summary if overview else None,
            keywords=overview.keywords if overview else [],
        )

    async def generate_chat_title(self, message: str) -> str:
        """
        Generate a short title for a new chat session from its first
        message. See rag/gemini.py -- this never raises; on any failure
        it falls back to a trimmed version of the message itself.
        """

        return await gemini.generate_chat_title(message)

    async def delete_document(self, document_id: str, owner_id: str) -> None:
        """
        Remove every chunk belonging to a document from the vector store.
        Called when a document is deleted so stale vectors don't remain
        queryable.
        """

        await pinecone_client.delete_document_vectors(
            document_id=document_id,
            owner_id=owner_id,
        )

    async def ask(
        self,
        question: str,
        owner_id: str,
        document_ids: list[str] | None,
        history: list[ChatMessage],
        document_titles: dict[str, str],
    ) -> AskResult:
        """
        Answer a question, grounded only in the retrieved chunks, with
        conversational memory applied when the question looks like a
        follow-up.

        `document_titles` maps document_id -> title for every document in
        scope, so citations can carry a human-readable title without an
        extra database round-trip inside the RAG package.
        """

        resolved_query = await memory.resolve_query(
            question=question,
            history=history,
            max_history_turns=settings.memory_history_turns,
        )

        chunks = await retrieval.retrieve(
            query=resolved_query,
            owner_id=owner_id,
            document_ids=document_ids,
        )

        conversation_text = memory.format_history_for_prompt(
            history, max_turns=settings.memory_history_turns
        )

        user_prompt = prompt_context.build_user_prompt(
            question=question,
            chunks=chunks,
            conversation_history=conversation_text,
        )

        try:
            structured = await gemini.generate_answer(
                system_instruction=prompt_context.SYSTEM_INSTRUCTION,
                user_prompt=user_prompt,
            )
        except AnswerGenerationError:
            if not chunks:
                # No context was found at all; degrade to a clear
                # "can't answer" response instead of surfacing a raw
                # generation error to the user.
                return AskResult(
                    answer=(
                        "I couldn't find relevant information in the "
                        "selected documents to answer this question."
                    ),
                    citations=[],
                    is_answerable=False,
                    confidence=0.0,
                    resolved_query=resolved_query,
                )
            raise

        final_citations = citations.build_citations(
            used_labels=structured.used_citation_labels,
            chunks=chunks,
            document_titles=document_titles,
        )

        return AskResult(
            answer=structured.answer,
            citations=final_citations,
            is_answerable=structured.is_answerable,
            confidence=structured.confidence,
            resolved_query=resolved_query,
        )