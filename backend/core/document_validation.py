from pathlib import Path

import pymupdf

from core.exceptions import InvalidDocumentError


MAX_FILE_SIZE = 20 * 1024 * 1024  # 20 MB per file
MAX_DOCUMENTS_PER_USER = 15
MAX_TOTAL_STORAGE_PER_USER = 100 * 1024 * 1024  # 100 MB in GridFS
MAX_PDF_PAGES = 30
MAX_EXTRACTED_TOKENS = 30_000


ALLOWED_EXTENSIONS = {
    ".pdf",
    ".docx",
    ".txt",
}


ALLOWED_MIME_TYPES = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "text/plain",
}


def validate_filename(filename: str) -> None:
    """
    Validate the uploaded filename.

    The filename is used as metadata only; the actual file is stored
    in GridFS. We still reject suspicious or malformed names.
    """

    if not filename.strip():
        raise InvalidDocumentError("Filename cannot be empty.")

    path = Path(filename)

    if path.name != filename:
        raise InvalidDocumentError("Invalid filename.")

    if filename in {".", ".."}:
        raise InvalidDocumentError("Invalid filename.")


def validate_file_type(
    filename: str,
    mime_type: str | None,
) -> None:
    """
    Validate both extension and MIME type.

    Both checks are performed because MIME type comes from the client
    and should not be trusted by itself.
    """

    extension = Path(filename).suffix.lower()

    if extension not in ALLOWED_EXTENSIONS:
        raise InvalidDocumentError(
            "Unsupported file format."
        )

    if mime_type not in ALLOWED_MIME_TYPES:
        raise InvalidDocumentError(
            "Unsupported file type."
        )


def validate_file_size(size: int) -> None:
    """
    Reject files larger than the configured maximum size.
    """

    if size <= 0:
        raise InvalidDocumentError(
            "File cannot be empty."
        )

    if size > MAX_FILE_SIZE:
        raise InvalidDocumentError(
            "File exceeds the maximum allowed size of 20 MB."
        )


def validate_total_storage(
    current_storage_bytes: int,
    incoming_file_size: int,
) -> None:
    """Reject uploads that would exceed the user's GridFS storage quota."""

    if current_storage_bytes + incoming_file_size > MAX_TOTAL_STORAGE_PER_USER:
        raise InvalidDocumentError(
            "Total document storage limit of 100 MB per user would be exceeded."
        )


def validate_document_content(
    file_bytes: bytes,
    filename: str,
    mime_type: str | None,
) -> None:
    """
    Inspect document content before GridFS upload and Gemini ingestion.

    PDF page count is a physical-page rule. Extracted token count is the
    cross-format safety rule for Gemini and applies to PDF, DOCX, and TXT.
    OCR is intentionally not attempted in this phase.
    """

    extension = Path(filename).suffix.lower()

    if extension == ".pdf" or mime_type == "application/pdf":
        try:
            pdf = pymupdf.open(stream=file_bytes, filetype="pdf")
            try:
                page_count = pdf.page_count
            finally:
                pdf.close()
        except Exception as exc:
            raise InvalidDocumentError(
                "Unable to read the PDF file."
            ) from exc

        if page_count > MAX_PDF_PAGES:
            raise InvalidDocumentError(
                "PDF exceeds the maximum allowed page count of 30 pages."
            )

    # Import lazily so the basic validation module does not initialize the
    # complete RAG stack while unrelated application modules are imported.
    from rag.chunking import count_tokens, extract_blocks

    try:
        blocks = extract_blocks(file_bytes, filename, mime_type)
    except InvalidDocumentError:
        raise
    except Exception as exc:
        raise InvalidDocumentError(
            "Unable to extract readable text from the document."
        ) from exc

    extracted_token_count = sum(
        count_tokens(block.text)
        for block in blocks
    )

    if extracted_token_count <= 0:
        raise InvalidDocumentError(
            "Document contains no extractable text. OCR is not supported yet."
        )

    if extracted_token_count > MAX_EXTRACTED_TOKENS:
        raise InvalidDocumentError(
            "Document contains more than the maximum allowed extracted "
            "content of 30,000 tokens."
        )
