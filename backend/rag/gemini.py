"""
Thin wrapper around the google-genai SDK.

Covers the Gemini calls the RAG pipeline needs:
  - embed_documents / embed_query: gemini-embedding-001, 768-dim, L2 normalized
  - generate_answer: gemini-2.5-flash-lite, structured JSON output
  - rewrite_query: a small gemini-2.5-flash-lite call used only for
    follow-up query rewriting (see rag/memory.py)
  - generate_document_overview: a short summary + keywords for a
    document, generated once after ingestion (see rag/rag.py)
  - generate_chat_title: a short title for a new chat session, from its
    first message (see services/chat_service.py)

This module never talks to MongoDB, Pinecone, or Hugging Face. It is pure
Gemini I/O so the rest of the pipeline can be tested/mocked independently.
"""

from __future__ import annotations

import asyncio
import logging
import math

from google import genai
from google.genai import types
from pydantic import BaseModel

from config import settings
from core.exceptions import AnswerGenerationError, EmbeddingGenerationError
from rag.resilience import CallFailed, call_with_retry, classify_error

logger = logging.getLogger(__name__)

_client: genai.Client | None = None

# Per-attempt timeout and retry budget for calls to Gemini. Kept as
# module constants here (rather than in config/settings) since these are
# internal resilience knobs for this module, not product configuration.
_EMBED_TIMEOUT_SECONDS = 60.0
_EMBED_MAX_ATTEMPTS = 3
_EMBED_BASE_DELAY_SECONDS = 2.0

_GENERATE_TIMEOUT_SECONDS = 45.0
_GENERATE_MAX_ATTEMPTS = 2
_GENERATE_BASE_DELAY_SECONDS = 2.0


def _get_client() -> genai.Client:
    global _client
    if _client is None:
        _client = genai.Client(api_key=settings.gemini_api_key)
    return _client


def _l2_normalize(values: list[float]) -> list[float]:
    """
    gemini-embedding-001 vectors are only pre-normalized at the model's
    native 3072 dimensions. Any other requested output_dimensionality
    (768, in our case) must be L2-normalized manually.
    """

    norm = math.sqrt(sum(v * v for v in values))

    if norm == 0:
        return values

    return [v / norm for v in values]


async def embed_documents(texts: list[str]) -> list[list[float]]:
    """
    Embed a batch of document chunks for storage (RETRIEVAL_DOCUMENT task
    type). Returns one 768-dim, L2-normalized vector per input text, in
    the same order.
    """

    return await _embed(texts, task_type="RETRIEVAL_DOCUMENT")


async def embed_query(text: str) -> list[float]:
    """
    Embed a single user query for retrieval (RETRIEVAL_QUERY task type).
    """

    vectors = await _embed([text], task_type="RETRIEVAL_QUERY")
    return vectors[0]


async def _embed(texts: list[str], task_type: str) -> list[list[float]]:
    if not texts:
        return []

    client = _get_client()

    async def call():
        return await asyncio.to_thread(
            client.models.embed_content,
            model=settings.gemini_embedding_model,
            contents=texts,
            config=types.EmbedContentConfig(
                task_type=task_type,
                output_dimensionality=settings.gemini_embedding_dimensions,
            ),
        )

    total_chars = sum(len(t) for t in texts)

    try:
        response = await call_with_retry(
            call,
            stage="EMBEDDING",
            attempts=_EMBED_MAX_ATTEMPTS,
            timeout_seconds=_EMBED_TIMEOUT_SECONDS,
            base_delay_seconds=_EMBED_BASE_DELAY_SECONDS,
            context=f"texts={len(texts)} chars={total_chars} task_type={task_type}",
        )
    except CallFailed as failed:
        # The per-attempt timeout above is what stops this from hanging
        # forever (and a document being stuck on "processing" forever):
        # even a Gemini call that never comes back now fails after
        # _EMBED_TIMEOUT_SECONDS instead of blocking indefinitely. The
        # bracketed label (e.g. EMBEDDING:RATE_LIMIT) is what ends up in
        # processing.error on the document, via document_service.py's
        # existing failure handling, so the reason is visible without
        # needing to go dig through Render logs.
        raise EmbeddingGenerationError(
            f"[EMBEDDING:{failed.reason}] Gemini embedding failed for "
            f"{len(texts)} chunk(s) (~{total_chars} chars) after "
            f"{failed.attempts_made} attempt(s): {failed.original}"
        ) from failed

    if not response.embeddings:
        raise EmbeddingGenerationError("[EMBEDDING:EMPTY_RESPONSE] Gemini returned no embeddings.")

    return [_l2_normalize(list(e.values)) for e in response.embeddings]


class StructuredAnswer(BaseModel):
    """
    Schema Gemini is asked to fill in for a grounded answer. `citations`
    holds only the citation *labels* the model actually used inline in
    `answer` (e.g. "1", "2") — everything else about a citation (document,
    page, heading) is filled in afterwards from the retrieval layer, never
    trusted from the model. See rag/citations.py.
    """

    answer: str
    is_answerable: bool
    used_citation_labels: list[str]
    confidence: float


async def generate_answer(
    system_instruction: str,
    user_prompt: str,
) -> StructuredAnswer:
    """
    Call Gemini for the final grounded answer, with structured JSON
    output so the response can be parsed and validated reliably.
    """

    client = _get_client()

    async def call():
        return await asyncio.to_thread(
            client.models.generate_content,
            model=settings.gemini_generation_model,
            contents=user_prompt,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                response_mime_type="application/json",
                response_schema=StructuredAnswer,
                temperature=0.2,
            ),
        )

    try:
        response = await call_with_retry(
            call,
            stage="ANSWER_GENERATION",
            attempts=_GENERATE_MAX_ATTEMPTS,
            timeout_seconds=_GENERATE_TIMEOUT_SECONDS,
            base_delay_seconds=_GENERATE_BASE_DELAY_SECONDS,
            context=f"prompt_chars={len(user_prompt)}",
        )
    except CallFailed as failed:
        raise AnswerGenerationError(
            f"[ANSWER_GENERATION:{failed.reason}] Gemini answer generation "
            f"failed after {failed.attempts_made} attempt(s): {failed.original}"
        ) from failed

    if response.parsed is not None:
        return response.parsed

    # Fall back to manual parsing if the SDK could not auto-parse (e.g.
    # the model returned JSON that matches the schema loosely).
    try:
        return StructuredAnswer.model_validate_json(response.text or "")
    except Exception as exc:
        raise AnswerGenerationError(
            "[ANSWER_GENERATION:BAD_SCHEMA] Gemini response did not match "
            "the expected answer schema."
        ) from exc


async def rewrite_query(
    conversation_context: str,
    follow_up_question: str,
) -> str:
    """
    Rewrite a follow-up question into a standalone query using
    conversation context, for retrieval purposes only. The rewritten
    query is never shown to the user or stored in place of their
    original message.
    """

    client = _get_client()

    prompt = (
        "Rewrite the follow-up question as a standalone question that "
        "does not depend on the conversation history. Keep it concise. "
        "Respond with only the rewritten question, nothing else.\n\n"
        f"Conversation so far:\n{conversation_context}\n\n"
        f"Follow-up question: {follow_up_question}"
    )

    try:
        response = await asyncio.wait_for(
            asyncio.to_thread(
                client.models.generate_content,
                model=settings.gemini_generation_model,
                contents=prompt,
                config=types.GenerateContentConfig(temperature=0.0),
            ),
            timeout=_GENERATE_TIMEOUT_SECONDS,
        )
    except Exception as exc:
        # Query rewriting is a cost-saving convenience, not a critical
        # path, so any failure here still falls back to the question as
        # originally asked rather than failing the whole request -- that
        # part is unchanged. What's new is the timeout above (so a hung
        # call can't block a chat response forever) and this log line,
        # so a pattern of rewrite failures shows up in Render logs
        # instead of failing completely silently.
        logger.warning(
            "QUERY_REWRITE failed | reason=%s error=%s",
            classify_error(exc), exc,
        )
        return follow_up_question

    rewritten = (response.text or "").strip()

    return rewritten or follow_up_question


class DocumentOverview(BaseModel):
    """
    Schema Gemini fills in for a document's auto-generated summary +
    keywords, shown on the document details screen once ingestion
    finishes. `keywords` as returned by Gemini is treated as a draft --
    generate_document_overview() keeps only the ones that actually occur
    in the excerpt they were drawn from, same "never trust the LLM for
    metadata" principle already applied to citations (rag/citations.py).
    """

    summary: str
    keywords: list[str]


_OVERVIEW_MAX_KEYWORDS = 8


async def generate_document_overview(excerpt: str) -> DocumentOverview | None:
    """
    Generate a short (2-3 sentence) summary plus a handful of important
    keywords for a document, from an excerpt of its extracted text.

    This is a best-effort, non-critical add-on to ingestion: unlike
    embedding, a failure here must never fail the whole document. Any
    problem (timeout, rate limit, bad/empty response) is logged and
    swallowed, and the caller gets back None -- meaning "no overview
    this time" -- so the document still becomes Ready without one.
    """

    excerpt = excerpt.strip()

    if not excerpt:
        return None

    client = _get_client()

    prompt = (
        "Read the following excerpt from a document and respond with:\n"
        "1. A concise 2-3 sentence summary of what the document covers.\n"
        f"2. Up to {_OVERVIEW_MAX_KEYWORDS} important keywords or key "
        "phrases, copied exactly as they appear in the excerpt below. Do "
        "not invent, translate, or rephrase them -- use the exact "
        "wording found in the text.\n\n"
        f"Excerpt:\n{excerpt}"
    )

    async def call():
        return await asyncio.to_thread(
            client.models.generate_content,
            model=settings.gemini_generation_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=DocumentOverview,
                temperature=0.2,
            ),
        )

    try:
        response = await call_with_retry(
            call,
            stage="DOCUMENT_OVERVIEW",
            attempts=_GENERATE_MAX_ATTEMPTS,
            timeout_seconds=_GENERATE_TIMEOUT_SECONDS,
            base_delay_seconds=_GENERATE_BASE_DELAY_SECONDS,
            context=f"excerpt_chars={len(excerpt)}",
        )
    except CallFailed as failed:
        logger.warning(
            "DOCUMENT_OVERVIEW failed | reason=%s attempts=%d error=%s",
            failed.reason, failed.attempts_made, failed.original,
        )
        return None

    if response.parsed is not None:
        overview = response.parsed
    else:
        try:
            overview = DocumentOverview.model_validate_json(response.text or "")
        except Exception as exc:
            logger.warning(
                "DOCUMENT_OVERVIEW response did not match the expected "
                "schema | error=%s", exc,
            )
            return None

    # Never trust the LLM for metadata: only keep a keyword that actually
    # occurs in the excerpt it was drawn from (case-insensitive).
    excerpt_lower = excerpt.lower()
    verified_keywords = [
        keyword.strip()
        for keyword in overview.keywords
        if keyword.strip() and keyword.strip().lower() in excerpt_lower
    ][:_OVERVIEW_MAX_KEYWORDS]

    summary = overview.summary.strip()

    if not summary:
        return None

    return DocumentOverview(summary=summary, keywords=verified_keywords)


_TITLE_FALLBACK_MAX_CHARS = 60


async def generate_chat_title(message: str) -> str:
    """
    Generate a short title for a new chat session from its first user
    message (the same idea as Gmail/Drive auto-naming an item from its
    content). Never raises: on any failure this falls back to a trimmed
    version of the message itself, so a session is never left without
    some title.
    """

    client = _get_client()

    prompt = (
        "Write a short title (4-6 words, no punctuation at the end, no "
        "surrounding quotes) that describes what this chat message is "
        "about. Reply with only the title, nothing else.\n\n"
        f"Message: {message}"
    )

    title = ""

    try:
        response = await asyncio.wait_for(
            asyncio.to_thread(
                client.models.generate_content,
                model=settings.gemini_generation_model,
                contents=prompt,
                config=types.GenerateContentConfig(temperature=0.3),
            ),
            timeout=_GENERATE_TIMEOUT_SECONDS,
        )
        title = (response.text or "").strip().strip('"').strip("'").strip()
    except Exception as exc:
        # Cosmetic, not a critical path -- same reasoning as
        # rewrite_query above. Logged so a pattern of failures is
        # visible, but a single failure never blocks the chat response.
        logger.warning(
            "CHAT_TITLE_GENERATION failed | reason=%s error=%s",
            classify_error(exc), exc,
        )

    return title or _fallback_chat_title(message)


def _fallback_chat_title(message: str) -> str:
    """
    A short, deterministic title derived straight from the message text,
    used whenever Gemini doesn't return one. Guarantees a session is
    never left on a blank title.
    """

    trimmed = " ".join(message.strip().split())

    if not trimmed:
        return "New chat"

    if len(trimmed) <= _TITLE_FALLBACK_MAX_CHARS:
        return trimmed

    truncated = trimmed[:_TITLE_FALLBACK_MAX_CHARS].rsplit(" ", 1)[0]

    return (truncated or trimmed[:_TITLE_FALLBACK_MAX_CHARS]) + "…"