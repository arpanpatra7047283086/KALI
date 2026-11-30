from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    Query,
    UploadFile,
    status,
)
from fastapi.responses import StreamingResponse

from dependencies import get_current_user, get_document_service

from schemas.document import (
    DocumentListResponse,
    DocumentResponse,
    DocumentStatus,
    DocumentUpdateRequest,
    DocumentUsageResponse,
)
from schemas.user import UserResponse
from services.document_service import DocumentService
from core.exceptions import DocumentNotFoundError

router = APIRouter(
    prefix="/api/documents",
    tags=["Documents"],
)


def _document_to_response(document: dict) -> DocumentResponse:
    """
    Build a DocumentResponse from a raw document record, including the
    processing status and the post-ingestion fields (page/chunk count,
    summary, keywords) that trigger_ingestion fills in once a document
    becomes Ready. Used by every endpoint below instead of repeating
    this mapping four times, so the response shape can't drift between
    them.
    """

    metadata = document.get("metadata") or {}

    return DocumentResponse(
        id=str(document["_id"]),
        title=document["title"],
        filename=document["filename"],
        mime_type=document["mime_type"],
        size=document["size"],
        status=document["status"],
        created_at=document["created_at"],
        updated_at=document["updated_at"],
        processing=document.get("processing") or {},
        page_count=metadata.get("page_count"),
        chunk_count=metadata.get("chunk_count"),
        summary=document.get("overview"),
        keywords=document.get("glossary") or [],
    )

# POST   /api/documents
@router.post(
    "",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document(
    background_tasks: BackgroundTasks,
    title: str = Form(...),
    file: UploadFile = File(...),
    current_user: UserResponse = Depends(get_current_user),
    document_service: DocumentService = Depends(get_document_service),
) -> DocumentResponse:

    document = await document_service.upload(
        owner_id=current_user.id,
        title=title,
        file=file,
    )

    background_tasks.add_task(
        document_service.trigger_ingestion,
        document_id=str(document["_id"]),
        owner_id=current_user.id,
    )

    return _document_to_response(document)

# GET    /api/documents
@router.get(
    "",
    response_model=DocumentListResponse,
)
async def list_documents(
    search: str | None = Query(
        default=None,
        min_length=1,
        max_length=100,
    ),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    status: DocumentStatus | None = Query(default=None),
    current_user: UserResponse = Depends(get_current_user),
    document_service: DocumentService = Depends(get_document_service),
) -> DocumentListResponse:

    result = await document_service.list(
        owner_id=current_user.id,
        page=page,
        limit=limit,
        status=status,
        search=search,
    )

    return DocumentListResponse(
        documents=[
            _document_to_response(document)
            for document in result["documents"]
        ],
        total=result["total"],
        page=result["page"],
        limit=result["limit"],
    )

# GET /api/documents/usage
@router.get(
    "/usage",
    response_model=DocumentUsageResponse,
)
async def get_document_usage(
    current_user: UserResponse = Depends(get_current_user),
    document_service: DocumentService = Depends(get_document_service),
) -> DocumentUsageResponse:
    usage = await document_service.get_usage(
        owner_id=current_user.id,
    )
    return DocumentUsageResponse(**usage)

# DELETE /api/documents
@router.delete(
    "",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_all_documents(
    current_user: UserResponse = Depends(get_current_user),
    document_service: DocumentService = Depends(get_document_service),
) -> None:
    """Delete all documents owned by the authenticated user."""

    await document_service.delete_all_for_owner(
        owner_id=current_user.id,
    )

# TODO: If file storage is migrated from MongoDB GridFS to object storage
# (e.g., S3-compatible storage), this endpoint can return a signed URL
# instead of streaming the file through FastAPI.

# GET    /api/documents/{document_id}/raw
@router.get(
    "/{document_id}/raw",
)
async def get_raw_document(
    document_id: str,
    current_user: UserResponse = Depends(get_current_user),
    document_service: DocumentService = Depends(get_document_service),
):
    document, file = await document_service.get_raw(
        document_id=document_id,
        owner_id=current_user.id,
    )

    async def file_stream():
        while True:
            chunk = await file.read(1024 * 1024)

            if not chunk:
                break

            yield chunk

    return StreamingResponse(
        file_stream(),
        media_type=document["mime_type"],
        headers={
            "Content-Disposition": (
                f'inline; filename="{document["filename"]}"'
            )
        },
    )

# PATCH  /api/documents/{document_id}
@router.patch(
    "/{document_id}",
    response_model=DocumentResponse,
)
async def update_document(
    document_id: str,
    request: DocumentUpdateRequest,
    current_user: UserResponse = Depends(get_current_user),
    document_service: DocumentService = Depends(get_document_service),
) -> DocumentResponse:

    document = await document_service.update(
        document_id=document_id,
        owner_id=current_user.id,
        request=request,
    )

    if document is None:
        raise DocumentNotFoundError()

    return _document_to_response(document)

# DELETE /api/documents/{document_id}
@router.delete(
    "/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_document(
    document_id: str,
    current_user: UserResponse = Depends(get_current_user),
    document_service: DocumentService = Depends(get_document_service),
) -> None:

    await document_service.delete(
        document_id=document_id,
        owner_id=current_user.id,
    )

# GET    /api/documents/{document_id}
@router.get(
    "/{document_id}",
    response_model=DocumentResponse,
)
async def get_document(
    document_id: str,
    current_user: UserResponse = Depends(get_current_user),
    document_service: DocumentService = Depends(get_document_service),
) -> DocumentResponse:

    document = await document_service.get_by_id(
        document_id=document_id,
        owner_id=current_user.id,
    )

    if document is None:
        raise DocumentNotFoundError()

    return _document_to_response(document)