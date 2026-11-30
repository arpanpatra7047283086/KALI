import hashlib
from datetime import datetime, timezone
from typing import Any

from core.exceptions import (
    InactiveUserError,
    InvalidCredentialsError,
    InvalidTokenError,
    OTPResendCooldownError,
    OTPVerificationError,
    UserAlreadyExistsError,
)
from core.security import (
    create_access_token,
    create_password_reset_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)

from repositories.user_repository import UserRepository
from repositories.password_reset_token_repository import PasswordResetTokenRepository
from schemas.auth import (
    LoginRequest,
    RefreshTokenRequest,
    RegisterRequest,
    TokenResponse,
)

from services.document_service import DocumentService
from services.otp_service import OTPService
from services.profile_service import ProfileService


class AuthService:

    def __init__(
        self,
        user_repository: UserRepository,
        otp_service: OTPService,
        password_reset_token_repository: PasswordResetTokenRepository,
        document_service: DocumentService | None = None,
        profile_service: ProfileService | None = None,
    ) -> None:
        self.user_repository = user_repository
        self.otp_service = otp_service
        self.password_reset_token_repository = password_reset_token_repository
        self.document_service = document_service
        self.profile_service = profile_service

    async def register(
        self,
        request: RegisterRequest,
    ) -> dict[str, Any]:

        # 1. Check whether email already exists.
        existing_user = await self.user_repository.get_by_email(
            request.email
        )

        # 2. Handle an existing account.
        if existing_user is not None:

            # Verified users cannot register again.
            if existing_user["email_verified"]:
                raise UserAlreadyExistsError()

            # Existing account is unverified.
            # Update registration details and send a fresh OTP.
            password_hash = hash_password(request.password)

            user = await self.user_repository.update_registration(
                user_id=str(existing_user["_id"]),
                name=request.name,
                password_hash=password_hash,
            )

            if user is None:
                raise UserAlreadyExistsError()

            await self.otp_service.send_otp(
                email=request.email,
                purpose="email_verification",
            )

            return user

        # 3. Hash password for a new user.
        password_hash = hash_password(request.password)

        # 4. Create an unverified user.
        user = await self.user_repository.create(
            name=request.name,
            email=request.email,
            password_hash=password_hash,
        )

        # 5. Send email verification OTP.
        try:
            await self.otp_service.send_otp(
                email=request.email,
                purpose="email_verification",
            )

        except Exception:
            # Email delivery failed.
            # Remove the newly created user so the registration
            # does not leave behind an unusable account.
            await self.user_repository.delete(
                str(user["_id"])
            )

            raise

        return user
    
    async def verify_email(
        self,
        email: str,
        otp: str,
    ) -> dict[str, Any]:

        # 1. Verify the OTP.
        is_valid = await self.otp_service.verify(
            email=email,
            purpose="email_verification",
            otp=otp,
        )

        if not is_valid:
            raise OTPVerificationError()

        # 2. Find the user.
        user = await self.user_repository.get_by_email(email)

        if user is None:
            raise InvalidCredentialsError()

        # 3. Mark email as verified and activate the account.
        verified_user = await self.user_repository.verify_email(
            str(user["_id"])
        )

        if verified_user is None:
            raise InvalidCredentialsError()

        return verified_user
    
    async def resend_verification_otp(
        self,
        email: str,
    ) -> None:

        # 1. Find the user.
        user = await self.user_repository.get_by_email(email)

        # 2. Only unverified users can request a verification OTP.
        if user is None or user["email_verified"]:
            return

        # 3. Send a new verification OTP.
        await self.otp_service.send_otp(
            email=email,
            purpose="email_verification",
        )

    async def request_delete_account_otp(self, email: str) -> None:
        """Send an OTP required before permanently deleting an account."""

        await self.otp_service.send_otp(
            email=email,
            purpose="account_deletion",
        )


    async def delete_account(self, user_id: str, otp: str) -> None:
        """Verify the deletion OTP and permanently remove the user's data."""

        user = await self.user_repository.get_by_id(user_id)

        if user is None or not user["is_active"]:
            raise InvalidTokenError()

        is_valid = await self.otp_service.verify(
            email=user["email"],
            purpose="account_deletion",
            otp=otp,
        )

        if not is_valid:
            raise OTPVerificationError()

        if self.document_service is not None:
            await self.document_service.delete_all_for_owner(user_id)

        if self.profile_service is not None:
            await self.profile_service.delete_avatar(user_id)

        await self.password_reset_token_repository.delete_for_user(user_id)
        await self.otp_service.delete_for_email(user["email"])

        deleted = await self.user_repository.delete(user_id)

        if not deleted:
            raise InvalidTokenError()

    async def forgot_password(
        self,
        email: str,
    ) -> None:

        # 1. Find the user.
        user = await self.user_repository.get_by_email(email)

        # 2. Do not reveal whether the account exists.
        if user is None:
            return

        # 3. Only verified accounts can reset their password.
        if not user["email_verified"]:
            return

        # 4. Send a password-reset OTP.
        try:
            await self.otp_service.send_otp(
                email=email,
                purpose="password_reset",
            )
        except OTPResendCooldownError:
            # Do not reveal that a recent OTP exists.
            return

    async def verify_reset_otp(
        self,
        email: str,
        otp: str,
    ) -> str:

        # 1. Find the user.
        user = await self.user_repository.get_by_email(email)

        if user is None or not user["email_verified"]:
            raise OTPVerificationError()

        # 2. Verify the password-reset OTP.
        is_valid = await self.otp_service.verify(
            email=email,
            purpose="password_reset",
            otp=otp,
        )

        if not is_valid:
            raise OTPVerificationError()

        # 3. Create a short-lived password-reset token.
        reset_token = create_password_reset_token(
            str(user["_id"])
        )

        # 4. Store only a hash of the reset token.
        token_hash = hashlib.sha256(
            reset_token.encode("utf-8")
        ).hexdigest()

        # 5. Invalidate any previously issued reset tokens.
        await self.password_reset_token_repository.invalidate_previous(
            user_id=str(user["_id"]),
        )

        # 6. Store the token server-side.
        payload = decode_token(reset_token)

        expires_at = datetime.fromtimestamp(
            payload["exp"],
            tz=timezone.utc,
        )

        await self.password_reset_token_repository.create(
            token_hash=token_hash,
            user_id=str(user["_id"]),
            expires_at=expires_at,
        )

        return reset_token

    async def reset_password(self, reset_token: str, new_password: str) -> None:
        # 1. Decode and validate the reset token.
        payload = decode_token(reset_token)

        if payload.get("type") != "password_reset":
            raise InvalidTokenError()

        user_id = payload.get("sub")
        if not user_id:
            raise InvalidTokenError()

        # 2. Hash the token and consume it atomically.
        token_hash = hashlib.sha256(
            reset_token.encode("utf-8")
        ).hexdigest()

        stored_token = await self.password_reset_token_repository.consume(
            token_hash=token_hash,
        )

        if stored_token is None:
            raise InvalidTokenError()

        # 3. Make sure the token belongs to the same user.
        if stored_token["user_id"] != user_id:
            raise InvalidTokenError()

        # 4. Verify that the user still exists and is active.
        user = await self.user_repository.get_by_id(user_id)

        if user is None or not user["is_active"]:
            raise InvalidTokenError()

        # 5. Update the password.
        password_hash = hash_password(new_password)

        updated_user = await self.user_repository.update_password(
            user_id=user_id,
            password_hash=password_hash,
        )

        if updated_user is None:
            raise InvalidTokenError()

    async def login(
        self,
        request: LoginRequest,
    ) -> TokenResponse:

        # 1. Find user.
        user = await self.user_repository.get_by_email(
            request.email
        )

        if user is None:
            raise InvalidCredentialsError()

        # 2. Check account status.
        if not user["is_active"]:
            raise InactiveUserError()

        # 3. Verify password.
        if not verify_password(
            request.password,
            user["password_hash"],
        ):
            raise InvalidCredentialsError()

        # 4. Generate tokens.
        user_id = str(user["_id"])

        access_token = create_access_token(user_id)
        refresh_token = create_refresh_token(user_id)

        return TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
        )

    # TODO: Implement server-side refresh-token rotation and revocation.
    # Store refresh-token identifiers server-side, rotate the refresh token on
    # every successful refresh, reject previously used tokens, and revoke all
    # active refresh tokens on logout or password reset.

    async def refresh(
        self,
        request: RefreshTokenRequest,
    ) -> TokenResponse:

        # 1. Decode and validate JWT.
        payload = decode_token(request.refresh_token)

        # 2. Make sure this is actually a refresh token.
        if payload.get("type") != "refresh":
            raise InvalidTokenError()

        # 3. Get user ID.
        user_id = payload.get("sub")

        if not user_id:
            raise InvalidTokenError()

        # 4. Make sure user still exists.
        user = await self.user_repository.get_by_id(user_id)

        if user is None or not user["is_active"]:
            raise InvalidTokenError()

        # 5. Issue new tokens.
        access_token = create_access_token(user_id)
        refresh_token = create_refresh_token(user_id)

        return TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
        )