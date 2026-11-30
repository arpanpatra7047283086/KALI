"""
Citation validation and construction.

Two principles drive this module, both learned during the original
build-out of this pipeline:

  1. Metadata trust boundary: page numbers and document/chunk
     identifiers are ALWAYS taken from the retrieval layer's own
     RetrievedChunk records, never from anything Gemini says about them.
  2. Citation validation must not be overly strict: a response that
     legitimately found no supporting evidence (is_answerable=False,
     empty used_citation_labels) is valid and must not be rejected as if
     it were a malformed answer.

Citation's fields (document_id, chunk_id, page, text) match the team's
chat document spec exactly. document_titles is still accepted here for
callers that want a title lookup available, but it is no longer stored
on Citation itself since the spec doesn't include it.
"""

from __future__ import annotations

from schemas.ragschemas import Citation, RetrievedChunk

_TEXT_MAX_CHARS = 240


def build_citations(
    used_labels: list[str],
    chunks: list[RetrievedChunk],
    document_titles: dict[str, str],
) -> list[Citation]:
    """
    Build the final Citation list for a generated answer.

    `used_labels` are the citation numbers (as strings, e.g. "1", "2")
    Gemini reported relying on, matching the position of a chunk in
    `chunks` (1-indexed, as shown to the model in the prompt). Only
    labels that correspond to an actual retrieved chunk are kept — any
    label Gemini invented that doesn't map to position 1..len(chunks) is
    silently dropped rather than causing the whole response to be
    rejected, since a partially-correct citation list is still useful
    and safer to drop-filter than to fail on.

    `document_titles` (document_id -> title) is accepted for callers
    that need it for other purposes, but is not stored on Citation
    itself, since the team's spec only calls for document_id, chunk_id,
    page, and text.
    """

    citations: list[Citation] = []

    for label in used_labels:
        index = _label_to_index(label)

        if index is None or not (1 <= index <= len(chunks)):
            # Not a real citation the model could have used; ignore
            # rather than fail the response. This is the "insufficient
            # evidence" / overly-strict-validation lesson: an answer
            # with zero valid citations is still a legitimate response
            # (e.g. is_answerable=False), not an error.
            continue

        chunk = chunks[index - 1]

        citations.append(
            Citation(
                document_id=chunk.metadata.document_id,
                chunk_id=chunk.chunk_id,
                page=chunk.metadata.page_number,
                text=_truncate(chunk.text),
            )
        )

    return citations


def _label_to_index(label: str) -> int | None:
    try:
        return int(str(label).strip())
    except (TypeError, ValueError):
        return None


def _truncate(text: str) -> str:
    text = text.strip()
    if len(text) <= _TEXT_MAX_CHARS:
        return text
    return text[:_TEXT_MAX_CHARS].rstrip() + "…"
