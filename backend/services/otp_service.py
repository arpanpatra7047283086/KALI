from datetime import datetime, timedelta, timezone
from typing import Any

from core.exceptions import OTPResendCooldownError
from core.otp import generate_otp, hash_otp, verify_otp
from config import settings

from repositories.otp_repository import OTPRepository
from services.email_service import EmailService


class OTPService:

    def __init__(
        self,
        otp_repository: OTPRepository,
        email_service: EmailService,
    ) -> None:
        self.otp_repository = otp_repository
        self.email_service = email_service

    async def send_otp(
        self,
        email: str,
        purpose: str,
    ) -> None:
        """
        Generate, store, and send a new OTP.
        """
    
        # Check whether a recent OTP already exists.
        existing_otp = await self.otp_repository.get_latest(
            email=email,
            purpose=purpose,
        )
    
        if existing_otp is not None:
            cooldown_until = (
                existing_otp["created_at"]
                + timedelta(
                    seconds=settings.otp_resend_cooldown_seconds
                )
            )
    
            now = datetime.now(timezone.utc)
    
            if now < cooldown_until:
                remaining_seconds = int(
                    (cooldown_until - now).total_seconds()
                )
            
                raise OTPResendCooldownError(
                    remaining_seconds=remaining_seconds,
                )
    
        # Invalidate any previous OTP.
        await self.otp_repository.invalidate_previous(
            email=email,
            purpose=purpose,
        )
    
        # Generate a new OTP.
        otp = generate_otp()
    
        # Store only the hash.
        otp_hash = hash_otp(otp)
    
        expires_at = (
            datetime.now(timezone.utc)
            + timedelta(
                minutes=settings.otp_expire_minutes
            )
        )
    
        otp_record = await self.otp_repository.create(
            email=email,
            purpose=purpose,
            otp_hash=otp_hash,
            expires_at=expires_at,
        )
    
        try:
            # Send the actual OTP.
            if purpose == "email_verification":
                self.email_service.send_verification_otp(
                    to=email,
                    otp=otp,
                )
    
            elif purpose == "password_reset":
                self.email_service.send_password_reset_otp(
                    to=email,
                    otp=otp,
                )
            elif purpose == "account_deletion":
                self.email_service.send_account_deletion_otp(
                    to=email,
                    otp=otp,
                )
    
            else:
                raise ValueError("Invalid OTP purpose.")
    
        except Exception:
            # Email delivery failed after the OTP was stored.
            # Remove the OTP so it cannot remain active.
            await self.otp_repository.delete(
                otp_record["_id"],
            )
    
            raise

    async def verify(
        self,
        email: str,
        purpose: str,
        otp: str,
    ) -> bool:
        """
        Verify an OTP for the specified email and purpose.
        """

        record = await self.otp_repository.get_latest(
            email=email,
            purpose=purpose,
        )

        if record is None:
            return False

        # Check expiration.
        now = datetime.now(timezone.utc)

        if now >= record["expires_at"]:
            return False

        # Check maximum attempts.
        if record["attempts"] >= settings.otp_max_attempts:
            return False

        # Count this verification attempt.
        updated_record = await self.otp_repository.increment_attempts(
            record["_id"],
        )

        if updated_record is None:
            return False

        # Verify the submitted OTP.
        if not verify_otp(
            otp,
            updated_record["otp_hash"],
        ):
            return False

        # OTP can only be used once.
        await self.otp_repository.mark_used(
            updated_record["_id"],
        )

        return True
    
    async def delete_for_email(self, email: str) -> int:
        """Delete all OTP records associated with an email address."""
    
        return await self.otp_repository.delete_for_email(email)