from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field, model_validator

from schemas.ragschemas import IngestionStatus


class DocumentStatus(str, Enum):
    UPLOADED = "uploaded"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class DocumentResponse(BaseModel):
    id: str
    title: str
    filename: str
    mime_type: str
    size: int
    status: DocumentStatus
    created_at: datetime
    updated_at: datetime

    # Mirrors the document's `processing` sub-document (current step,
    # percent complete, last error if any).
    processing: IngestionStatus = Field(default_factory=IngestionStatus)

    # Populated once ingestion finishes; None/empty before that (and
    # page_count/chunk_count stay None permanently for DOCX/TXT, which
    # have no concept of a page).
    page_count: int | None = None
    chunk_count: int | None = None
    summary: str | None = None
    keywords: list[str] = Field(default_factory=list)


class DocumentUpdateRequest(BaseModel):
    title: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
    )

    @model_validator(mode="after")
    def validate_update(self):
        if self.title is None:
            raise ValueError("At least one field must be provided.")

        return self


class DocumentListResponse(BaseModel):
    documents: list[DocumentResponse]
    total: int
    page: int
    limit: int


class DocumentQuotaResponse(BaseModel):
    used: int
    limit: int
    remaining: int


class StorageQuotaResponse(BaseModel):
    used_bytes: int
    used_mb: float
    limit_bytes: int
    limit_mb: int
    remaining_bytes: int
    remaining_mb: float


class DocumentUsageResponse(BaseModel):
    documents: DocumentQuotaResponse
    storage: StorageQuotaResponse
    status_counts: dict[str, int]