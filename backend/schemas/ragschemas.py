from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field, model_validator


# Ingestion---------------------------------------------------------------------------

class IngestionStatus(BaseModel):
    """
    Mirrors the `processing` sub-document already stored on a document
    record (see schemas/document.py). Returned when the client polls
    ingestion progress.
    """

    current_step: str | None = None
    progress: int = Field(default=0, ge=0, le=100)
    error: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None


class ChunkMetadata(BaseModel):
    """
    Metadata attached to a single chunk at ingestion time. This is the only
    source of truth for citation page/heading information — it is never
    re-derived from LLM output at answer time.
    """

    document_id: str
    chunk_index: int
    page_number: int | None = None
    heading: str | None = None
    section_path: str | None = None


# Retrieval --------------------------------------------------------------------

class RetrievedChunk(BaseModel):
    """
    A single chunk returned by the retrieval pipeline, after hybrid search
    and (optionally) reranking.
    """

    chunk_id: str
    text: str
    score: float
    dense_score: float | None = None
    sparse_score: float | None = None
    rerank_score: float | None = None
    metadata: ChunkMetadata


# Citations ----------------------------------------------------------------------------

class Citation(BaseModel):
    """
    A citation attached to a generated answer, matching the team's chat
    document spec exactly. Every field is sourced strictly from the
    retrieval layer's own RetrievedChunk records, never from the LLM's
    own output.
    """

    document_id: str
    chunk_id: str
    page: int | None = None
    text: str


# Chat / conversational memory --------------------------------------------------------------------

class MessageRole(str, Enum):
    USER = "user"
    ASSISTANT = "assistant"


class ChatMessage(BaseModel):
    """
    A single message inside a Chat document's embedded `messages` array.
    Matches the team's chat document spec: `message_id`, `role`,
    `content`, `citations`, `created_at`. `is_answerable` is kept as an
    extra field (defaulting to True) since the RAG pipeline's
    insufficient-evidence signal is still useful to preserve per message,
    even though it isn't in the original spec.
    """

    message_id: str
    role: MessageRole
    content: str
    citations: list[Citation] = Field(default_factory=list)
    is_answerable: bool | None = None
    created_at: datetime


class ChatSessionCreateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    document_ids: list[str] | None = Field(
        default=None,
        description="Optional set of document IDs to scope this session to.",
    )


class ChatSessionUpdateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_title(self):
        if not self.title.strip():
            raise ValueError("Chat title must not be blank.")
        return self


class ChatSessionResponse(BaseModel):
    """
    API response shape for a single chat. Field names here match the
    team's spec (`chat_id`, `document_ids`) rather than the generic
    `id` used elsewhere in the codebase, since this is the chat
    document's own identity.
    """

    chat_id: str
    owner_id: str
    title: str
    document_ids: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class ChatSessionListResponse(BaseModel):
    sessions: list[ChatSessionResponse]
    total: int
    page: int
    limit: int


class ChatMessageListResponse(BaseModel):
    messages: list[ChatMessage]
    total: int


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    document_ids: list[str] | None = Field(
        default=None,
        description="Restrict retrieval to these document IDs. "
        "Defaults to the session's document_ids if not provided.",
    )

    @model_validator(mode="after")
    def validate_question(self):
        if not self.question.strip():
            raise ValueError("Question must not be blank.")

        return self


class ChatResponse(BaseModel):
    chat_id: str
    message_id: str
    answer: str
    title: str | None = None
    citations: list[Citation] = Field(default_factory=list)
    is_answerable: bool
    confidence: float = Field(ge=0.0, le=1.0)


class FeedbackRequest(BaseModel):
    """
    Thumbs up/down feedback on a single assistant message.
    """

    is_positive: bool
    comment: str | None = Field(default=None, max_length=1000)
