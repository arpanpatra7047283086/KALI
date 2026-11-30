from fastapi import APIRouter, BackgroundTasks, Depends, Query, status

from dependencies import get_chat_service, get_current_user
from schemas.ragschemas import (
    ChatMessageListResponse,
    ChatRequest,
    ChatResponse,
    ChatSessionCreateRequest,
    ChatSessionListResponse,
    ChatSessionUpdateRequest,
    ChatSessionResponse,
)
from schemas.user import UserResponse
from services.chat_service import ChatService

router = APIRouter(
    prefix="/api/chat",
    tags=["Chat"],
)


def _session_to_response(session: dict) -> ChatSessionResponse:
    return ChatSessionResponse(
        chat_id=str(session["_id"]),
        owner_id=str(session["owner_id"]),
        title=session["title"],
        document_ids=session.get("document_ids", []),
        created_at=session["created_at"],
        updated_at=session["updated_at"],
    )


# POST   /api/chat/sessions
@router.post(
    "/sessions",
    response_model=ChatSessionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_session(
    request: ChatSessionCreateRequest,
    current_user: UserResponse = Depends(get_current_user),
    chat_service: ChatService = Depends(get_chat_service),
) -> ChatSessionResponse:

    session = await chat_service.create_session(
        owner_id=current_user.id,
        title=request.title,
        document_ids=request.document_ids,
    )

    return _session_to_response(session)


# GET    /api/chat/sessions
@router.get(
    "/sessions",
    response_model=ChatSessionListResponse,
)
async def list_sessions(
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    current_user: UserResponse = Depends(get_current_user),
    chat_service: ChatService = Depends(get_chat_service),
) -> ChatSessionListResponse:

    result = await chat_service.list_sessions(
        owner_id=current_user.id,
        page=page,
        limit=limit,
    )

    return ChatSessionListResponse(
        sessions=[_session_to_response(s) for s in result["sessions"]],
        total=result["total"],
        page=page,
        limit=limit,
    )


# GET    /api/chat/sessions/{session_id}
@router.get(
    "/sessions/{session_id}",
    response_model=ChatSessionResponse,
)
async def get_session(
    session_id: str,
    current_user: UserResponse = Depends(get_current_user),
    chat_service: ChatService = Depends(get_chat_service),
) -> ChatSessionResponse:

    session = await chat_service.get_session(
        session_id=session_id,
        owner_id=current_user.id,
    )

    return _session_to_response(session)

# PATCH  /api/chat/sessions/{session_id}
@router.patch(
    "/sessions/{session_id}",
    response_model=ChatSessionResponse,
)
async def rename_session(
    session_id: str,
    request: ChatSessionUpdateRequest,
    current_user: UserResponse = Depends(get_current_user),
    chat_service: ChatService = Depends(get_chat_service),
) -> ChatSessionResponse:
    session = await chat_service.rename_session(
        session_id=session_id,
        owner_id=current_user.id,
        request=request,
    )
    return _session_to_response(session)


# DELETE /api/chat/sessions/{session_id}
@router.delete(
    "/sessions/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_session(
    session_id: str,
    current_user: UserResponse = Depends(get_current_user),
    chat_service: ChatService = Depends(get_chat_service),
) -> None:

    await chat_service.delete_session(
        session_id=session_id,
        owner_id=current_user.id,
    )


# GET    /api/chat/sessions/{session_id}/messages
@router.get(
    "/sessions/{session_id}/messages",
    response_model=ChatMessageListResponse,
)
async def list_messages(
    session_id: str,
    current_user: UserResponse = Depends(get_current_user),
    chat_service: ChatService = Depends(get_chat_service),
) -> ChatMessageListResponse:

    result = await chat_service.list_messages(
        session_id=session_id,
        owner_id=current_user.id,
    )

    return ChatMessageListResponse(**result)


# POST   /api/chat/sessions/{session_id}/messages
@router.post(
    "/sessions/{session_id}/messages",
    response_model=ChatResponse,
    status_code=status.HTTP_201_CREATED,
)
async def ask_question(
    session_id: str,
    request: ChatRequest,
    background_tasks: BackgroundTasks,
    current_user: UserResponse = Depends(get_current_user),
    chat_service: ChatService = Depends(get_chat_service),
) -> ChatResponse:

    result = await chat_service.ask(
        session_id=session_id,
        owner_id=current_user.id,
        question=request.question,
        document_ids=request.document_ids,
    )

    # Not part of the ChatResponse schema -- pulled off the result dict
    # before building the response. If this was the session's first
    # message, rename it from "New chat" in the background so the
    # answer isn't held up waiting on it.
    is_first_message = result.pop("is_first_message", False)

    if is_first_message:
        background_tasks.add_task(
            chat_service.generate_session_title,
            session_id=session_id,
            owner_id=current_user.id,
            first_message=request.question,
        )

    return ChatResponse(**result)