"""
Document ingestion: format-specific text extraction plus structure-aware,
token-based chunking.

Supported formats: PDF (PyMuPDF, font-size based heading detection), DOCX
(python-docx, style based heading detection), and TXT (heuristic pattern
matching). Every extractor returns a flat list of "blocks" in document
order, each tagged as a heading, paragraph, or table row, which the
chunker then folds into token-sized chunks without cutting a heading or a
table row in half.

This module is pure text-processing: it never touches MongoDB or GridFS.
Callers (rag.py) are responsible for fetching raw file bytes via the
existing repository layer and handing them to `extract_blocks`.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from enum import Enum

import pymupdf
from docx import Document as DocxDocument
from docx.table import Table as DocxTable
from docx.text.paragraph import Paragraph as DocxParagraph

from core.exceptions import UnsupportedFileFormatError

try:
    import tiktoken

    _ENCODING = tiktoken.get_encoding("cl100k_base")
except Exception:
    # tiktoken fetches its BPE ranks from a remote blob on first use.
    # If that fetch fails (offline / restricted network), fall back to a
    # cheap heuristic so ingestion never hard-fails because of the
    # tokenizer alone.
    _ENCODING = None


def count_tokens(text: str) -> int:
    """
    Approximate token count for a piece of text.

    Uses tiktoken's cl100k_base encoding when available. Falls back to a
    chars-per-token heuristic (~4 chars/token for English text) if the
    tokenizer's data could not be loaded.
    """

    if not text:
        return 0

    if _ENCODING is not None:
        return len(_ENCODING.encode(text, disallowed_special=()))

    return max(1, len(text) // 4)


class BlockType(str, Enum):
    HEADING = "heading"
    PARAGRAPH = "paragraph"
    TABLE_ROW = "table_row"


@dataclass
class Block:
    """
    A single unit of extracted content, in document order.
    """

    text: str
    block_type: BlockType
    page_number: int | None = None
    heading_level: int | None = None
    heading: str | None = None  # nearest enclosing heading, filled in after extraction


@dataclass
class Chunk:
    """
    A finished chunk ready for embedding + storage.
    """

    text: str
    chunk_index: int
    page_number: int | None
    heading: str | None
    section_path: str | None
    token_count: int = field(default=0)


# ---------------------------------------------------------------------------
# Extraction
# ---------------------------------------------------------------------------

def extract_blocks(
    file_bytes: bytes,
    filename: str,
    mime_type: str | None = None,
) -> list[Block]:
    """
    Extract a flat, ordered list of blocks from a document's raw bytes.

    Dispatches on file extension (falling back to mime_type) since that is
    what the existing document_validation module already relies on for
    format checks.
    """

    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""

    if extension == "pdf" or mime_type == "application/pdf":
        return _extract_pdf(file_bytes)

    if extension == "docx" or mime_type == (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    ):
        return _extract_docx(file_bytes)

    if extension == "txt" or mime_type == "text/plain":
        return _extract_txt(file_bytes)

    raise UnsupportedFileFormatError(
        f"Cannot ingest file '{filename}': unsupported format for RAG processing."
    )


def _extract_pdf(file_bytes: bytes) -> list[Block]:
    """
    Extract blocks from a PDF using font-size based heading detection.

    Strategy: compute the most common ("body") font size across the whole
    document, then treat any span meaningfully larger than that as a
    heading. Headers/footers (repeated text in the top/bottom margin on
    most pages) are stripped before heading detection so page furniture
    doesn't get misclassified as headings.
    """

    doc = pymupdf.open(stream=file_bytes, filetype="pdf")

    try:
        span_sizes: list[float] = []
        raw_pages: list[list[dict]] = []

        for page in doc:
            page_dict = page.get_text("dict")
            raw_pages.append(page_dict["blocks"])

            for block in page_dict["blocks"]:
                for line in block.get("lines", []):
                    for span in line.get("spans", []):
                        text = span.get("text", "").strip()
                        if text:
                            span_sizes.append(round(span["size"], 1))

        body_size = _most_common(span_sizes) if span_sizes else 11.0

        # Identify repeated header/footer lines: text that appears near-
        # identically on more than half the pages, in the top or bottom
        # 10% of the page height. Digits are normalized before comparing
        # so templates like "Page 1 of 12" / "Page 2 of 12" are still
        # recognized as the same repeating footer despite the changing
        # page number.
        page_height = doc[0].rect.height if doc.page_count else 792.0
        margin = page_height * 0.10
        line_counts: dict[str, int] = {}

        def normalize_for_repetition(text: str) -> str:
            return re.sub(r"\d+", "#", text)

        for page_index, blocks in enumerate(raw_pages):
            for block in blocks:
                for line in block.get("lines", []):
                    line_text = "".join(
                        span.get("text", "") for span in line.get("spans", [])
                    ).strip()
                    if not line_text:
                        continue
                    bbox = line.get("bbox")
                    if not bbox:
                        continue
                    y0 = bbox[1]
                    if y0 <= margin or y0 >= (page_height - margin):
                        key = normalize_for_repetition(line_text)
                        line_counts[key] = line_counts.get(key, 0) + 1

        header_footer_threshold = max(2, doc.page_count // 2)
        header_footer_keys = {
            key
            for key, count in line_counts.items()
            if count >= header_footer_threshold
        }

        blocks: list[Block] = []

        for page_index, page_blocks in enumerate(raw_pages):
            page_number = page_index + 1

            for block in page_blocks:
                for line in block.get("lines", []):
                    spans = line.get("spans", [])
                    line_text = "".join(
                        span.get("text", "") for span in spans
                    ).strip()

                    if not line_text or normalize_for_repetition(line_text) in header_footer_keys:
                        continue

                    max_size = max(
                        (round(s["size"], 1) for s in spans if s.get("text", "").strip()),
                        default=body_size,
                    )

                    is_heading = max_size >= body_size + 2

                    if is_heading:
                        level = 1 if max_size >= body_size + 6 else 2
                        blocks.append(
                            Block(
                                text=line_text,
                                block_type=BlockType.HEADING,
                                page_number=page_number,
                                heading_level=level,
                            )
                        )
                    else:
                        blocks.append(
                            Block(
                                text=line_text,
                                block_type=BlockType.PARAGRAPH,
                                page_number=page_number,
                            )
                        )

        return _merge_adjacent_paragraphs(blocks)
    finally:
        doc.close()


def _extract_docx(file_bytes: bytes) -> list[Block]:
    """
    Extract blocks from a DOCX using paragraph style names to detect
    headings ("Heading 1".."Heading 9"), walking the document body in
    order so tables stay interleaved with the surrounding paragraphs
    rather than being appended at the end.
    """

    document = DocxDocument(io.BytesIO(file_bytes))
    blocks: list[Block] = []

    for child in document.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]

        if tag == "p":
            paragraph = DocxParagraph(child, document)
            text = paragraph.text.strip()

            if not text:
                continue

            # paragraph.style is None whenever the paragraph's style id
            # doesn't resolve against this document's style definitions
            # (seen with .docx files produced/re-saved by tools other than
            # Word, e.g. some Google Docs exports). Treat that the same as
            # "no special style" instead of crashing on .name.
            style = paragraph.style
            style_name = (style.name or "").lower() if style is not None else ""
            heading_match = re.match(r"heading\s*(\d+)", style_name)

            if heading_match:
                blocks.append(
                    Block(
                        text=text,
                        block_type=BlockType.HEADING,
                        heading_level=int(heading_match.group(1)),
                    )
                )
            elif style_name == "title":
                blocks.append(
                    Block(text=text, block_type=BlockType.HEADING, heading_level=1)
                )
            else:
                blocks.append(Block(text=text, block_type=BlockType.PARAGRAPH))

        elif tag == "tbl":
            table = DocxTable(child, document)

            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells]

                if any(cells):
                    row_text = " | ".join(cells)
                    blocks.append(Block(text=row_text, block_type=BlockType.TABLE_ROW))

    return blocks


_TXT_HEADING_PATTERN = re.compile(
    r"""
    ^(
        \#{1,6}\s+.+                  # markdown-style headings
        |[A-Z0-9][A-Z0-9\s\-:]{3,80}  # ALL CAPS short lines
        |\d+(\.\d+)*\.?\s+[A-Z].{0,80}$  # numbered section headings, e.g. "1.2 Overview"
    )$
    """,
    re.VERBOSE,
)


def _extract_txt(file_bytes: bytes) -> list[Block]:
    """
    Extract blocks from a plain text file using heuristic pattern matching
    to guess at headings: markdown-style "#" prefixes, short ALL-CAPS
    lines, and numbered section headers.
    """

    text = file_bytes.decode("utf-8", errors="replace")
    lines = text.splitlines()

    blocks: list[Block] = []

    for raw_line in lines:
        line = raw_line.strip()

        if not line:
            continue

        if _TXT_HEADING_PATTERN.match(line) and len(line) <= 100:
            level = 1
            if line.startswith("#"):
                level = min(6, len(line) - len(line.lstrip("#")))
                line = line.lstrip("#").strip()

            blocks.append(
                Block(text=line, block_type=BlockType.HEADING, heading_level=level)
            )
        else:
            blocks.append(Block(text=line, block_type=BlockType.PARAGRAPH))

    return _merge_adjacent_paragraphs(blocks)


def _merge_adjacent_paragraphs(blocks: list[Block]) -> list[Block]:
    """
    Merge consecutive PARAGRAPH blocks on the same page into a single
    block, so chunking works with whole paragraphs instead of individual
    lines. Headings and table rows are left untouched as boundaries.
    """

    merged: list[Block] = []

    for block in blocks:
        if (
            block.block_type == BlockType.PARAGRAPH
            and merged
            and merged[-1].block_type == BlockType.PARAGRAPH
            and merged[-1].page_number == block.page_number
        ):
            merged[-1] = Block(
                text=f"{merged[-1].text} {block.text}",
                block_type=BlockType.PARAGRAPH,
                page_number=block.page_number,
            )
        else:
            merged.append(block)

    return merged


def _most_common(values: list[float]) -> float:
    counts: dict[float, int] = {}
    for v in values:
        counts[v] = counts.get(v, 0) + 1
    return max(counts.items(), key=lambda item: item[1])[0]


# ---------------------------------------------------------------------------
# Chunking
# ---------------------------------------------------------------------------

def chunk_blocks(
    blocks: list[Block],
    chunk_size_tokens: int,
    chunk_overlap_tokens: int,
) -> list[Chunk]:
    """
    Fold a flat list of blocks into token-sized chunks.

    Rules:
      - A heading always starts a new chunk and is carried as context
        (`heading`) for every chunk under it, until the next heading of
        the same or higher level.
      - A table row is never split across chunks; if adding a table row
        would overflow the current chunk, the row starts a new chunk
        instead of being cut in half.
      - Regular paragraphs are packed greedily up to chunk_size_tokens,
        with chunk_overlap_tokens of trailing text carried into the next
        chunk for continuity. Overlap is only ever drawn from paragraph
        text, never from a table row, so a row can't leak into the next
        chunk under the guise of "context".
    """

    chunks: list[Chunk] = []

    heading_stack: list[tuple[int, str]] = []  # (level, text)

    # State for the chunk currently being accumulated. `heading` and
    # `section_path` are captured at the moment content is *added*, not
    # when the chunk is flushed, so a chunk is always attributed to the
    # heading that actually precedes its content.
    current_text_parts: list[str] = []
    current_tokens = 0
    current_page: int | None = None
    current_heading: str | None = None
    current_section_path: str | None = None
    last_paragraph_text: str | None = None
    chunk_index = 0

    def active_heading() -> str | None:
        return heading_stack[-1][1] if heading_stack else None

    def active_section_path() -> str | None:
        if not heading_stack:
            return None
        return " > ".join(text for _, text in heading_stack)

    def flush(overlap_text: str = "") -> None:
        nonlocal current_text_parts, current_tokens, chunk_index
        nonlocal current_heading, current_section_path, last_paragraph_text

        if not current_text_parts:
            return

        text = "\n".join(current_text_parts).strip()

        if text:
            chunks.append(
                Chunk(
                    text=text,
                    chunk_index=chunk_index,
                    page_number=current_page,
                    heading=current_heading,
                    section_path=current_section_path,
                    token_count=count_tokens(text),
                )
            )
            chunk_index += 1

        if overlap_text:
            current_text_parts = [overlap_text]
            current_tokens = count_tokens(overlap_text)
            last_paragraph_text = overlap_text
        else:
            current_text_parts = []
            current_tokens = 0
            last_paragraph_text = None

        # The new (possibly empty) chunk being accumulated belongs to
        # whatever heading is active right now.
        current_heading = active_heading()
        current_section_path = active_section_path()

    def trailing_overlap(text: str) -> str:
        if chunk_overlap_tokens <= 0 or not text:
            return ""

        words = text.split()
        overlap_words: list[str] = []

        for word in reversed(words):
            candidate = " ".join([word] + overlap_words)
            if count_tokens(candidate) > chunk_overlap_tokens:
                break
            overlap_words.insert(0, word)

        return " ".join(overlap_words)

    for block in blocks:
        if block.block_type == BlockType.HEADING:
            level = block.heading_level or 1

            # A heading always starts a fresh chunk under the *previous*
            # heading context, so flush before mutating the stack.
            flush()

            while heading_stack and heading_stack[-1][0] >= level:
                heading_stack.pop()
            heading_stack.append((level, block.text))

            current_heading = active_heading()
            current_section_path = active_section_path()
            current_page = block.page_number
            continue

        block_tokens = count_tokens(block.text)

        if block.block_type == BlockType.TABLE_ROW:
            # Never split a table row: if it doesn't fit, flush first
            # (using only paragraph-derived overlap, never the row itself).
            if current_tokens + block_tokens > chunk_size_tokens and current_text_parts:
                flush(overlap_text=trailing_overlap(last_paragraph_text or ""))

            current_text_parts.append(block.text)
            current_tokens += block_tokens
            current_page = block.page_number or current_page

            if current_tokens >= chunk_size_tokens:
                # Table content itself is never used as overlap seed.
                flush()
            continue

        # Regular paragraph.
        if current_tokens + block_tokens > chunk_size_tokens and current_text_parts:
            flush(overlap_text=trailing_overlap(last_paragraph_text or ""))

        current_text_parts.append(block.text)
        current_tokens += block_tokens
        current_page = block.page_number or current_page
        last_paragraph_text = block.text

    flush()

    return chunks
