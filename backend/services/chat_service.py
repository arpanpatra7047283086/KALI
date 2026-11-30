from datetime import datetime, timezone
from typing import Any

from bson import ObjectId

from core.exceptions import ChatSessionNotFoundError, DocumentNotReadyError
from rag.rag import RAGPipeline
from repositories.chat_repository import ChatRepository
from repositories.document_repository import DocumentRepository
from schemas.document import DocumentStatus
from schemas.ragschemas import (
    ChatMessage,
    Citation,
    MessageRole,
    ChatSessionUpdateRequest,
)


class ChatService:
    """
    Orchestrates the flow described by the project's memory design:

        User message -> ChatService/ChatRepository -> MongoDB
                              |
                              v
                        RAGPipeline.ask (rag/rag.py)

    ChatService owns all persistence (via ChatRepository) and is the
    only place that converts between MongoDB's plain dicts (the single
    Chat document with embedded messages) and the Pydantic schemas the
    API layer and the RAG package use.
    """

    def __init__(
        self,
        chat_repository: ChatRepository,
        document_repository: DocumentRepository,
        rag_pipeline: RAGPipeline,
    ) -> None:
        self.chat_repository = chat_repository
        self.document_repository = document_repository
        self.rag_pipeline = rag_pipeline

    # -- Chats -----------------------------------------------------------

    async def create_session(
        self,
        owner_id: str,
        title: str | None,
        document_ids: list[str] | None,
    ) -> dict[str, Any]:
        chat = await self.chat_repository.create_chat(
            owner_id=owner_id,
            title=title or "New chat",
            document_ids=document_ids,
        )

        if chat is None:
            raise ChatSessionNotFoundError("Could not create chat.")

        return chat

    async def list_sessions(
        self,
        owner_id: str,
        page: int = 1,
        limit: int = 20,
    ) -> dict[str, Any]:
        chats, total = await self.chat_repository.list_chats(
            owner_id=owner_id, page=page, limit=limit
        )

        return {"sessions": chats, "total": total, "page": page, "limit": limit}

    async def get_session(
        self,
        session_id: str,
        owner_id: str,
    ) -> dict[str, Any]:
        chat = await self.chat_repository.get_chat(session_id, owner_id)

        if chat is None:
            raise ChatSessionNotFoundError()

        return chat

    async def rename_session(
        self,
        session_id: str,
        owner_id: str,
        request: ChatSessionUpdateRequest,
    ) -> dict[str, Any]:
        chat = await self.chat_repository.update_chat_title(
            chat_id=session_id,
            owner_id=owner_id,
            title=request.title.strip(),
        )

        if chat is None:
            raise ChatSessionNotFoundError()

        return chat

    async def delete_session(self, session_id: str, owner_id: str) -> None:
        deleted = await self.chat_repository.delete_chat(session_id, owner_id)

        if not deleted:
            raise ChatSessionNotFoundError()

    # -- Messages ----------------------------------------------------

    async def list_messages(
        self,
        session_id: str,
        owner_id: str,
    ) -> dict[str, Any]:
        # get_session confirms ownership before returning any messages.
        await self.get_session(session_id, owner_id)

        raw_messages = await self.chat_repository.list_messages(session_id, owner_id)

        return {
            "messages": [_message_to_schema(m) for m in raw_messages],
            "total": len(raw_messages),
        }

    async def ask(
        self,
        session_id: str,
        owner_id: str,
        question: str,
        document_ids: list[str] | None,
    ) -> dict[str, Any]:
        """
        The full user-message flow: validate the chat and target
        documents, fetch recent history, call the RAG pipeline, then
        persist both the user's message and the assistant's reply into
        the chat's embedded messages array.
        """

        chat = await self.get_session(session_id, owner_id)

        scoped_document_ids = document_ids or chat.get("document_ids")

        document_titles = await self._resolve_and_validate_documents(
            scoped_document_ids, owner_id
        )

        chat_object_id = chat["_id"]

        # Fetch previous conversation history before adding the current question.
        raw_history = await self.chat_repository.get_recent_messages(
            chat_id=chat_object_id,
            limit=20,
        )

        history = [_message_to_schema(m) for m in raw_history]

        # No prior messages means this question is the session's first --
        # the API layer uses this to decide whether to kick off the
        # auto-title background task after the response is sent.
        is_first_message = len(raw_history) == 0

        # Persist the current user message before the assistant reply.
        await self.chat_repository.add_message(
            chat_id=chat_object_id,
            role=MessageRole.USER.value,
            content=question,
        )

        result = await self.rag_pipeline.ask(
            question=question,
            owner_id=owner_id,
            document_ids=scoped_document_ids,
            history=history,
            document_titles=document_titles,
        )

        citation_dicts = [c.model_dump() for c in result.citations]

        assistant_message = await self.chat_repository.add_message(
            chat_id=chat_object_id,
            role=MessageRole.ASSISTANT.value,
            content=result.answer,
            citations=citation_dicts,
            is_answerable=result.is_answerable,
        )

        return {
            "chat_id": str(chat_object_id),
            "message_id": assistant_message["message_id"],
            "answer": result.answer,
            "citations": result.citations,
            "is_answerable": result.is_answerable,
            "confidence": result.confidence,
            # Not part of the ChatResponse API schema -- the API layer
            # pops this off before building the response, and uses it to
            # decide whether to schedule the auto-title background task.
            "is_first_message": is_first_message,
        }

    async def generate_session_title(
        self,
        session_id: str,
        owner_id: str,
        first_message: str,
    ) -> None:
        """
        Background task: generate a short title for a session from its
        first message and save it, replacing the "New chat" placeholder.
        Mirrors DocumentService.trigger_ingestion's background-task
        shape. Never raises -- rag_pipeline.generate_chat_title already
        falls back to a trimmed version of the message on any failure,
        so there's always something to save.
        """

        title = await self.rag_pipeline.generate_chat_title(first_message)

        await self.chat_repository.update_title(
            chat_id=session_id,
            owner_id=owner_id,
            title=title,
        )

    async def _resolve_and_validate_documents(
        self,
        document_ids: list[str] | None,
        owner_id: str,
    ) -> dict[str, str]:
        """
        Confirm every requested document belongs to the user and is
        fully ingested (status == ready), and build the document_id ->
        title mapping the RAG pipeline needs for citations.
        """

        if not document_ids:
            return {}

        titles: dict[str, str] = {}

        for document_id in document_ids:
            document = await self.document_repository.get_by_id(
                document_id=document_id, owner_id=owner_id
            )

            if document is None:
                raise ChatSessionNotFoundError(
                    f"Document {document_id} not found."
                )

            if document.get("status") != DocumentStatus.READY.value:
                raise DocumentNotReadyError(
                    f"Document '{document.get('title', document_id)}' is still "
                    "processing and cannot be queried yet."
                )

            titles[document_id] = document.get("title", "Untitled document")

        return titles


def _message_to_schema(raw: dict[str, Any]) -> ChatMessage:
    return ChatMessage(
        message_id=raw["message_id"],
        role=MessageRole(raw["role"]),
        content=raw["content"],
        citations=[Citation(**c) for c in raw.get("citations", [])],
        is_answerable=raw.get("is_answerable"),
        created_at=raw["created_at"],
    )