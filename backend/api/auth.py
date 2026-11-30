from fastapi import APIRouter, Depends, status

from core.exceptions import InvalidCredentialsError
from dependencies import get_auth_service, get_current_user

from schemas.auth import (
    DeleteAccountRequest,
    ForgotPasswordRequest,
    LoginRequest,
    PasswordResetTokenResponse,
    RefreshTokenRequest,
    RegisterRequest,
    RequestDeleteAccountOTPRequest,
    ResendVerificationOTPRequest,
    ResetPasswordRequest,
    TokenResponse,
    VerifyEmailRequest,
    VerifyResetOTPRequest,
)
from schemas.user import UserResponse
from services.auth_service import AuthService


router = APIRouter(
    prefix="/api/auth",
    tags=["Authentication"],
)


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register(
    request: RegisterRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> UserResponse:

    user = await auth_service.register(request)

    return UserResponse(
        id=str(user["_id"]),
        name=user["name"],
        email=user["email"],
        is_active=user["is_active"],
        created_at=user["created_at"],
        updated_at=user["updated_at"],
    )

@router.post(
    "/verify-email",
    response_model=UserResponse,
)
async def verify_email(
    request: VerifyEmailRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> UserResponse:

    user = await auth_service.verify_email(
        email=request.email,
        otp=request.otp,
    )

    return UserResponse(
        id=str(user["_id"]),
        name=user["name"],
        email=user["email"],
        is_active=user["is_active"],
        created_at=user["created_at"],
        updated_at=user["updated_at"],
    )

@router.post(
    "/resend-verification-otp",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def resend_verification_otp(
    request: ResendVerificationOTPRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> None:

    await auth_service.resend_verification_otp(
        email=request.email,
    )

@router.post(
    "/request-delete-account-otp",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def request_delete_account_otp(
    request: RequestDeleteAccountOTPRequest,
    current_user: UserResponse = Depends(get_current_user),
    auth_service: AuthService = Depends(get_auth_service),
) -> None:
    """Send a short-lived OTP required for account deletion."""

    if str(request.email).casefold() != str(current_user.email).casefold():
        raise InvalidCredentialsError()

    await auth_service.request_delete_account_otp(
        email=str(request.email),
    )

@router.delete(
    "/delete-account",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_account(
    request: DeleteAccountRequest,
    current_user: UserResponse = Depends(get_current_user),
    auth_service: AuthService = Depends(get_auth_service),
) -> None:
    await auth_service.delete_account(
        user_id=current_user.id,
        otp=request.otp,
    )

@router.post(
    "/forgot-password",
    status_code=status.HTTP_200_OK,
)
async def forgot_password(
    request: ForgotPasswordRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> dict[str, str]:

    await auth_service.forgot_password(
        email=request.email,
    )

    return {
        "message": (
            "If an account with this email exists, "
            "a password reset OTP has been sent."
        )
    }

@router.post(
    "/verify-reset-otp",
    response_model=PasswordResetTokenResponse,
)
async def verify_reset_otp(
    request: VerifyResetOTPRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> PasswordResetTokenResponse:

    reset_token = await auth_service.verify_reset_otp(
        email=request.email,
        otp=request.otp,
    )

    return PasswordResetTokenResponse(
        reset_token=reset_token,
    )

@router.post(
    "/reset-password",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def reset_password(
    request: ResetPasswordRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> None:

    await auth_service.reset_password(
        reset_token=request.reset_token,
        new_password=request.new_password,
    )

@router.post(
    "/login",
    response_model=TokenResponse,
)
async def login(
    request: LoginRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> TokenResponse:

    return await auth_service.login(request)

@router.post(
    "/refresh",
    response_model=TokenResponse,
)
async def refresh(
    request: RefreshTokenRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> TokenResponse:

    return await auth_service.refresh(request)