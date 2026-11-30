import io
import logging
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from fastapi import UploadFile

from repositories.document_repository import DocumentRepository
from repositories.gridfs_repository import GridFSRepository

from schemas.document import (
    DocumentStatus,
    DocumentUpdateRequest,
)

from core.document_validation import (
    MAX_DOCUMENTS_PER_USER,
    MAX_TOTAL_STORAGE_PER_USER,
    validate_document_content,
    validate_file_size,
    validate_file_type,
    validate_filename,
    validate_total_storage,
)
from core.exceptions import (
    DocumentNotFoundError,
    InvalidDocumentError,
)
from rag.rag import RAGPipeline

logger = logging.getLogger(__name__)

class DocumentService:

    def __init__(
        self,
        document_repository: DocumentRepository,
        gridfs_repository: GridFSRepository,
        rag_pipeline: RAGPipeline,
    ) -> None:
        self.document_repository = document_repository
        self.gridfs_repository = gridfs_repository
        self.rag_pipeline = rag_pipeline

    async def upload(
        self,
        owner_id: str,
        title: str,
        file: UploadFile,
    ) -> dict[str, Any]:


        # Validate the uploaded file.
        filename = file.filename or "unnamed"
        mime_type = file.content_type

        validate_filename(filename)
        validate_file_type(filename, mime_type)

        # Read once so all validation checks use the exact bytes that will
        # be stored. The 20 MB validation runs before any GridFS write.
        file_bytes = await file.read()
        file_size = len(file_bytes)

        validate_file_size(file_size)

        # Check the user's document limit.
        document_count = await self.document_repository.count(owner_id)

        if document_count >= MAX_DOCUMENTS_PER_USER:
            raise InvalidDocumentError(
                "Maximum limit of 15 documents per user reached."
            )

        # Check the user's total raw GridFS storage quota.
        current_storage = await self.document_repository.total_size(owner_id)
        validate_total_storage(current_storage, file_size)

        # Check PDF page count and extracted-token limits before GridFS and
        # Gemini. OCR is not supported in the current ingestion phase.
        validate_document_content(
            file_bytes=file_bytes,
            filename=filename,
            mime_type=mime_type,
        )

        # 1. Store the actual file in GridFS.
        file_id = await self.gridfs_repository.upload(
            file=io.BytesIO(file_bytes),
            filename=filename,
            metadata={
                "owner_id": ObjectId(owner_id),
                "mime_type": mime_type,
            },
        )

        # 2. Build the document metadata record.
        now = datetime.now(timezone.utc)

        document = {
            "owner_id": ObjectId(owner_id),
            "title": title,
            "filename": file.filename or "unnamed",
            "mime_type": file.content_type or "application/octet-stream",
            "size": file_size,

            "storage": {
                "type": "gridfs",
                "file_id": file_id,
            },

            "status": DocumentStatus.UPLOADED.value,

            "processing": {
                "current_step": None,
                "progress": 0,
                "error": None,
                "started_at": None,
                "completed_at": None,
            },

            "metadata": {
                "page_count": None,
                "chunk_count": None,
                "word_count": None,
                "character_count": None,
                "language": None,
            },

            "overview": None,
            "glossary": [],
            "suggested_questions": [],

            "created_at": now,
            "updated_at": now,
        }

        # 3. Store document metadata in MongoDB.
        try:
            return await self.document_repository.create(document)

        except Exception:
            # Metadata creation failed after the file was uploaded.
            # Remove the GridFS file to avoid leaving an orphaned file.
            await self.gridfs_repository.delete(file_id)
            raise

    async def trigger_ingestion(
        self,
        document_id: str,
        owner_id: str,
    ) -> None:
        """
        Run the RAG ingestion pipeline for an uploaded document.

        This method is intended to run as a FastAPI background task.
        Processing failures are recorded on the document instead of
        being raised back to the upload request.
        """
        logger.info(
            "trigger_ingestion started | document_id=%s owner_id=%s",
            document_id,
            owner_id,
        )

        document = await self.document_repository.get_by_id(
            document_id=document_id,
            owner_id=owner_id,
        )

        if document is None:
            logger.error(
                "trigger_ingestion: document not found | document_id=%s owner_id=%s",
                document_id,
                owner_id,
            )
            return

        try:
            # Mark as processing immediately so the UI transitions from 'Uploaded' to 'Processing'
            await self.document_repository.update(
                document_id=document_id,
                owner_id=owner_id,
                updates={
                    "status": DocumentStatus.PROCESSING.value,
                    "processing.started_at": datetime.now(timezone.utc),
                    "processing.error": None,
                    "processing.progress": 5,
                    "processing.current_step": "extracting",
                },
            )

            file = await self.gridfs_repository.download(
                document["storage"]["file_id"]
            )

            if file is None:
                raise DocumentNotFoundError("Document file not found in storage.")

            file_bytes = await file.read()

            async def on_progress(step: str, progress: int) -> None:
                await self.document_repository.update(
                    document_id=document_id,
                    owner_id=owner_id,
                    updates={
                        "processing.current_step": step,
                        "processing.progress": progress,
                    },
                )

            result = await self.rag_pipeline.ingest_document(
                document_id=document_id,
                owner_id=owner_id,
                file_bytes=file_bytes,
                filename=document["filename"],
                mime_type=document.get("mime_type"),
                on_progress=on_progress,
            )

            await self.document_repository.update(
                document_id=document_id,
                owner_id=owner_id,
                updates={
                    "status": DocumentStatus.READY.value,
                    "processing.completed_at": datetime.now(timezone.utc),
                    "processing.error": None,
                    "processing.progress": 100,
                    "metadata.page_count": result.page_count,
                    "metadata.chunk_count": result.chunk_count,
                    "overview": result.summary,
                    "glossary": result.keywords,
                },
            )
            logger.info(
                "trigger_ingestion completed successfully | document_id=%s owner_id=%s chunks=%d",
                document_id,
                owner_id,
                result.chunk_count,
            )

        except Exception as exc:
            logger.exception(
                "trigger_ingestion failed | document_id=%s owner_id=%s: %s",
                document_id,
                owner_id,
                exc,
            )
            await self.document_repository.update(
                document_id=document_id,
                owner_id=owner_id,
                updates={
                    "status": DocumentStatus.FAILED.value,
                    "processing.error": str(exc),
                },
            )

    async def list(
        self,
        owner_id: str,
        page: int = 1,
        limit: int = 20,
        status: DocumentStatus | None = None,
        search: str | None = None,
    ) -> dict[str, Any]:
        """
        Return a paginated list of documents belonging to a user.
        """

        skip = (page - 1) * limit

        status_value = status.value if status is not None else None

        documents = await self.document_repository.list(
            owner_id=owner_id,
            skip=skip,
            limit=limit,
            status=status_value,
            search=search,
        )

        total = await self.document_repository.count(
            owner_id=owner_id,
            status=status_value,
            search=search,
        )

        return {
            "documents": documents,
            "total": total,
            "page": page,
            "limit": limit,
        }

    async def get_usage(self, owner_id: str) -> dict[str, Any]:
        """Return quota usage and document status counts for a user."""

        usage = await self.document_repository.usage(owner_id)

        document_count = usage["document_count"]
        total_size = usage["total_size"]

        remaining_documents = max(
            MAX_DOCUMENTS_PER_USER - document_count,
            0,
        )
        remaining_storage = max(
            MAX_TOTAL_STORAGE_PER_USER - total_size,
            0,
        )

        megabyte = 1024 * 1024

        status_counts = {
            status.value: usage["status_counts"].get(status.value, 0)
            for status in DocumentStatus
        }

        return {
            "documents": {
                "used": document_count,
                "limit": MAX_DOCUMENTS_PER_USER,
                "remaining": remaining_documents,
            },
            "storage": {
                "used_bytes": total_size,
                "used_mb": round(total_size / megabyte, 2),
                "limit_bytes": MAX_TOTAL_STORAGE_PER_USER,
                "limit_mb": MAX_TOTAL_STORAGE_PER_USER // megabyte,
                "remaining_bytes": remaining_storage,
                "remaining_mb": round(remaining_storage / megabyte, 2),
            },
            "status_counts": status_counts,
        }

    async def get_by_id(
        self,
        document_id: str,
        owner_id: str,
    ) -> dict[str, Any] | None:
        """
        Retrieve a document belonging to the specified user.
        """

        return await self.document_repository.get_by_id(
            document_id=document_id,
            owner_id=owner_id,
        )

    async def get_raw(
        self,
        document_id: str,
        owner_id: str,
    ):
        """
        Retrieve the raw file associated with a user's document.

        The document metadata is checked first so that GridFS files
        cannot be accessed without document ownership verification.
        """

        document = await self.document_repository.get_by_id(
            document_id=document_id,
            owner_id=owner_id,
        )

        if document is None:
            raise DocumentNotFoundError()

        file_id = document["storage"]["file_id"]

        file = await self.gridfs_repository.download(file_id)

        if file is None:
            raise DocumentNotFoundError(
                "Document file not found."
            )

        return document, file

    async def update(
        self,
        document_id: str,
        owner_id: str,
        request: DocumentUpdateRequest,
    ) -> dict[str, Any] | None:
        """
        Update user-editable document metadata.
        """

        updates = request.model_dump(exclude_none=True)

        return await self.document_repository.update(
            document_id=document_id,
            owner_id=owner_id,
            updates=updates,
        )


    async def delete(
        self,
        document_id: str,
        owner_id: str,
    ) -> None:
        """
        Delete a user's document and its associated GridFS file.
        """

        # 1. Delete the document metadata and retrieve the deleted record.
        document = await self.document_repository.delete(
            document_id=document_id,
            owner_id=owner_id,
        )

        if document is None:
            raise DocumentNotFoundError()

        # TODO: Improve deletion reliability before opening the final integration PR.
        #
        # Current flow deletes the MongoDB document metadata first, then removes
        # its RAG/Pinecone vectors and GridFS file. If either external cleanup
        # step fails after metadata deletion succeeds, the document record is
        # already gone and the remaining resource can become orphaned.
        #
        # Desired future behavior:
        # 1. Define a deletion/reconciliation strategy that does not silently
        #    lose track of failed RAG or GridFS cleanup.
        # 2. Make RAG/Pinecone cleanup idempotent so retries are safe.
        # 3. Make GridFS cleanup idempotent or retryable where possible.
        # 4. If cleanup cannot be completed synchronously, persist enough
        #    information to identify the pending cleanup and process it through
        #    a background/reconciliation mechanism.
        # 5. Ensure partial failures are observable through structured logging
        #    and/or document cleanup status rather than only a RuntimeError.
        # 6. Apply the same reliability strategy to delete_all_for_owner().
        #
        # This is intentionally deferred for the integration branch. Do not
        # redesign the existing deletion flow as part of the initial RAG merge.

        # 2. Delete the associated RAG vectors.
        await self.rag_pipeline.delete_document(
            document_id=document_id,
            owner_id=owner_id,
        )

        # 3. Retrieve the associated GridFS file ID.
        file_id = document["storage"]["file_id"]

        # 4. Delete the actual file from GridFS.
        deleted = await self.gridfs_repository.delete(file_id)

        if not deleted:
            # The document metadata is already deleted.
            # The GridFS file may need later cleanup.
            # Do not report the whole operation as successful.

            # TODO: Add a background cleanup/reconciliation mechanism for orphaned
            # GridFS files if metadata deletion succeeds but GridFS deletion fails.
            raise RuntimeError(
                "Document metadata deleted, but file deletion failed."
            )

    async def delete_all_for_owner(self, owner_id: str) -> int:
        """Delete all document metadata and GridFS files owned by a user."""

        documents = await self.document_repository.list_all_by_owner(
            owner_id
        )

        deleted_count = await self.document_repository.delete_all_by_owner(
            owner_id
        )

        for document in documents:
            document_id = str(document["_id"])

            await self.rag_pipeline.delete_document(
                document_id=document_id,
                owner_id=owner_id,
            )

            storage = document.get("storage") or {}
            file_id = storage.get("file_id")

            if file_id is not None:
                await self.gridfs_repository.delete(file_id)

        return deleted_count
