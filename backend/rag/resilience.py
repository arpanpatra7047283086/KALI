"""
Small, dependency-free resilience helpers shared across the rag/ package:
a per-call timeout plus bounded retry-with-backoff for calls to external
services (Gemini, Pinecone, ...), and simple error classification so a
failure shows up in logs as something useful instead of a raw stack trace.

Used by rag/gemini.py and rag/pinecone_client.py. This module deliberately
doesn't know which AppException subclass a caller should raise on final
failure -- each module wraps CallFailed into whatever error type fits its
own stage (EmbeddingGenerationError, VectorStoreError, ...), since that's
stage-specific and those classes already exist in core/exceptions.py.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Awaitable, Callable, TypeVar

logger = logging.getLogger(__name__)

T = TypeVar("T")

# Reasons a failure gets classified as. Plain strings (not an enum) so
# they can be embedded directly into log lines and error messages.
RATE_LIMIT = "RATE_LIMIT"
TIMEOUT = "TIMEOUT"
UNAVAILABLE = "UNAVAILABLE"
INVALID_REQUEST = "INVALID_REQUEST"
OTHER = "OTHER"

# Only these are worth retrying. A rate limit or a momentary outage often
# clears up on its own; a bad request or an unrecognized error won't fix
# itself no matter how many times it's retried, so those fail fast.
_RETRYABLE = {RATE_LIMIT, TIMEOUT, UNAVAILABLE}


def classify_error(exc: BaseException) -> str:
    """
    Best-effort classification of an exception raised by an external SDK
    (Gemini, Pinecone, requests, ...) into one of a handful of reasons, by
    looking at its type and message. This is heuristic, not exact -- it
    only needs to be good enough to (a) pick a retry strategy and (b)
    label logs/error messages so a human can tell at a glance what kind
    of failure happened.
    """

    if isinstance(exc, (asyncio.TimeoutError, TimeoutError)):
        return TIMEOUT

    text = f"{type(exc).__name__} {exc}".lower()

    if any(s in text for s in ("429", "rate limit", "resource_exhausted", "quota")):
        return RATE_LIMIT

    if any(s in text for s in ("503", "unavailable", "overloaded", "deadline")):
        return UNAVAILABLE

    if any(s in text for s in ("400", "invalid_argument", "invalid request")):
        return INVALID_REQUEST

    return OTHER


class CallFailed(Exception):
    """
    Raised by call_with_retry once every attempt has been exhausted (or
    immediately, for a non-retryable failure). Carries enough context for
    the caller to build a clear, labeled error message.
    """

    def __init__(self, reason: str, attempts_made: int, original: BaseException) -> None:
        self.reason = reason
        self.attempts_made = attempts_made
        self.original = original
        super().__init__(f"{reason} after {attempts_made} attempt(s): {original}")


async def call_with_retry(
    fn: Callable[[], Awaitable[T]],
    *,
    stage: str,
    attempts: int = 3,
    timeout_seconds: float = 60.0,
    base_delay_seconds: float = 2.0,
    context: str = "",
) -> T:
    """
    Call `fn()` (a zero-arg async callable, invoked fresh on every
    attempt) with:

      - a hard timeout per attempt, so a call that never comes back
        (a network stall, a provider that stops responding) can't block
        the ingestion/chat pipeline forever -- this is what was leaving
        documents stuck on "processing" indefinitely
      - up to `attempts` tries, but only for failures classified as
        temporary (rate limit, timeout, service unavailable); a
        permanent failure (bad request, etc.) raises immediately instead
        of wasting retries on something that will never succeed
      - exponential backoff between retries (base_delay, doubled each
        time), so a retry doesn't just immediately re-trigger the same
        rate limit

    Raises CallFailed once retries are exhausted or a non-retryable error
    occurs. Every attempt -- success or failure -- is logged with the
    stage, attempt number, and classified reason, so Render logs show the
    whole story instead of only the final failure line.
    """

    last_exc: BaseException | None = None

    for attempt in range(1, attempts + 1):
        try:
            return await asyncio.wait_for(fn(), timeout=timeout_seconds)
        except Exception as exc:
            reason = classify_error(exc)
            last_exc = exc

            logger.warning(
                "%s attempt %d/%d failed | reason=%s context=%s error=%s",
                stage, attempt, attempts, reason, context, exc,
            )

            if reason not in _RETRYABLE or attempt == attempts:
                raise CallFailed(reason, attempt, exc) from exc

            delay = base_delay_seconds * (2 ** (attempt - 1))
            logger.info(
                "%s retrying in %.0fs | next_attempt=%d/%d reason=%s context=%s",
                stage, delay, attempt + 1, attempts, reason, context,
            )
            await asyncio.sleep(delay)

    # Unreachable (the loop always returns or raises), but keeps
    # type-checkers happy about every path returning/raising.
    assert last_exc is not None
    raise CallFailed(classify_error(last_exc), attempts, last_exc) from last_exc