from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pymongo.asynchronous.database import AsyncDatabase

from core.exceptions import InvalidTokenError
from core.security import decode_token
from db.mongodb import mongodb
from schemas.user import UserResponse

from repositories.document_repository import DocumentRepository
from repositories.gridfs_repository import GridFSRepository
from repositories.chat_repository import ChatRepository
from repositories.otp_repository import OTPRepository
from repositories.password_reset_token_repository import PasswordResetTokenRepository
from repositories.profile_question_repository import ProfileQuestionRepository
from repositories.user_repository import UserRepository

from services.auth_service import AuthService
from services.chat_service import ChatService
from services.cloudinary_service import CloudinaryService
from services.document_service import DocumentService
from services.email_service import EmailService
from services.otp_service import OTPService
from services.profile_service import ProfileService

from rag.rag import RAGPipeline


bearer_scheme = HTTPBearer()


def get_database() -> AsyncDatabase:
    return mongodb.get_database()


def get_user_repository() -> UserRepository:
    database = get_database()
    return UserRepository(collection=database["users"])


def get_otp_repository() -> OTPRepository:
    return OTPRepository(collection=get_database()["otp_verifications"])


def get_email_service() -> EmailService:
    return EmailService()


def get_otp_service() -> OTPService:
    return OTPService(
        otp_repository=get_otp_repository(),
        email_service=get_email_service(),
    )


def get_password_reset_token_repository() -> PasswordResetTokenRepository:
    return PasswordResetTokenRepository(
        collection=get_database()["password_reset_tokens"]
    )


def get_auth_service() -> AuthService:
    return AuthService(
        user_repository=get_user_repository(),
        otp_service=get_otp_service(),
        password_reset_token_repository=get_password_reset_token_repository(),
        document_service=get_document_service(),
        profile_service=get_profile_service(),
    )


def get_gridfs_repository() -> GridFSRepository:
    return GridFSRepository(database=get_database())


def get_document_repository() -> DocumentRepository:
    return DocumentRepository(collection=get_database()["documents"])


def get_document_service() -> DocumentService:
    return DocumentService(
        document_repository=get_document_repository(),
        gridfs_repository=get_gridfs_repository(),
        rag_pipeline=get_rag_pipeline(),
    )


def get_profile_question_repository() -> ProfileQuestionRepository:
    return ProfileQuestionRepository(
        collection=get_database()["profile_setup_questions"]
    )


def get_cloudinary_service() -> CloudinaryService:
    return CloudinaryService()


def get_profile_service() -> ProfileService:
    return ProfileService(
        user_repository=get_user_repository(),
        question_repository=get_profile_question_repository(),
        cloudinary_service=get_cloudinary_service(),
    )


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    user_repository: UserRepository = Depends(get_user_repository),
) -> UserResponse:
    payload = decode_token(credentials.credentials)

    if payload.get("type") != "access":
        raise InvalidTokenError()

    user_id = payload.get("sub")
    if not user_id:
        raise InvalidTokenError()

    user = await user_repository.get_by_id(user_id)
    if user is None or not user["is_active"]:
        raise InvalidTokenError()

    return UserResponse(
        id=str(user["_id"]),
        name=user["name"],
        email=user["email"],
        is_active=user["is_active"],
        created_at=user["created_at"],
        updated_at=user["updated_at"],
    )


def get_chat_repository() -> ChatRepository:
    return ChatRepository(collection=get_database()["chats"])


def get_rag_pipeline() -> RAGPipeline:
    return RAGPipeline()


def get_chat_service() -> ChatService:
    return ChatService(
        chat_repository=get_chat_repository(),
        document_repository=get_document_repository(),
        rag_pipeline=get_rag_pipeline(),
    )
