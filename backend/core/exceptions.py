class AppException(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        status_code: int,
    ) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code

        super().__init__(message)


class UserAlreadyExistsError(AppException):
    def __init__(self) -> None:
        super().__init__(
            code="USER_ALREADY_EXISTS",
            message="A user with this email already exists.",
            status_code=409,
        )


class InvalidCredentialsError(AppException):
    def __init__(self) -> None:
        super().__init__(
            code="INVALID_CREDENTIALS",
            message="Invalid email or password.",
            status_code=401,
        )


class OTPVerificationError(AppException):
    def __init__(self) -> None:
        super().__init__(
            code="OTP_VERIFICATION_FAILED",
            message="Invalid or expired OTP.",
            status_code=400,
        )


class OTPResendCooldownError(AppException):
    def __init__(
        self,
        remaining_seconds: int,
    ) -> None:
        super().__init__(
            code="OTP_RESEND_COOLDOWN",
            message=(
                f"Please wait {remaining_seconds} seconds "
                "before requesting another OTP."
            ),
            status_code=429,
        )


class InactiveUserError(AppException):
    def __init__(self) -> None:
        super().__init__(
            code="USER_INACTIVE",
            message="User account is inactive.",
            status_code=403,
        )


class InvalidTokenError(AppException):
    def __init__(self) -> None:
        super().__init__(
            code="INVALID_TOKEN",
            message="Invalid or expired token.",
            status_code=401,
        )


class InvalidDocumentError(AppException):
    def __init__(
        self,
        message: str = "Invalid document.",
    ) -> None:
        super().__init__(
            code="INVALID_DOCUMENT",
            message=message,
            status_code=400,
        )


class UnsupportedFileFormatError(AppException):
    def __init__(
        self,
        message: str = "Unsupported file format.",
    ) -> None:
        super().__init__(
            code="UNSUPPORTED_FILE_FORMAT",
            message=message,
            status_code=415,
        )


class DocumentNotFoundError(AppException):
    def __init__(
        self,
        message: str = "Document not found.",
    ) -> None:
        super().__init__(
            code="DOCUMENT_NOT_FOUND",
            message=message,
            status_code=404,
        )


class ChatSessionNotFoundError(AppException):
    def __init__(
        self,
        message: str = "Chat session not found.",
    ) -> None:
        super().__init__(
            code="CHAT_SESSION_NOT_FOUND",
            message=message,
            status_code=404,
        )


class DocumentNotReadyError(AppException):
    def __init__(
        self,
        message: str = "Document is not ready for querying.",
    ) -> None:
        super().__init__(
            code="DOCUMENT_NOT_READY",
            message=message,
            status_code=409,
        )


class EmbeddingGenerationError(AppException):
    def __init__(
        self,
        message: str = "Failed to generate document embeddings.",
    ) -> None:
        super().__init__(
            code="EMBEDDING_GENERATION_FAILED",
            message=message,
            status_code=502,
        )


class AnswerGenerationError(AppException):
    def __init__(
        self,
        message: str = "Failed to generate an answer.",
    ) -> None:
        super().__init__(
            code="ANSWER_GENERATION_FAILED",
            message=message,
            status_code=502,
        )


class VectorStoreError(AppException):
    def __init__(
        self,
        message: str = "Vector store operation failed.",
    ) -> None:
        super().__init__(
            code="VECTOR_STORE_ERROR",
            message=message,
            status_code=502,
        )


class InvalidProfilePictureError(AppException):
    def __init__(
        self,
        message: str = "Invalid profile picture.",
    ) -> None:
        super().__init__(
            code="INVALID_PROFILE_PICTURE",
            message=message,
            status_code=400,
        )


class InvalidProfileSetupError(AppException):
    def __init__(
        self,
        message: str = "Invalid profile setup answers.",
    ) -> None:
        super().__init__(
            code="INVALID_PROFILE_SETUP",
            message=message,
            status_code=400,
        )


class ProfileSetupAlreadyCompletedError(AppException):
    def __init__(self) -> None:
        super().__init__(
            code="PROFILE_SETUP_ALREADY_COMPLETED",
            message="Profile setup has already been completed.",
            status_code=409,
        )


class CloudinaryNotConfiguredError(AppException):
    def __init__(self) -> None:
        super().__init__(
            code="CLOUDINARY_NOT_CONFIGURED",
            message="Profile picture storage is not configured.",
            status_code=503,
        )


class CloudinaryUploadError(AppException):
    def __init__(self) -> None:
        super().__init__(
            code="CLOUDINARY_UPLOAD_FAILED",
            message="Profile picture upload failed.",
            status_code=502,
        )