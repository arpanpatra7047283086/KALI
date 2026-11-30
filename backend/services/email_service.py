from typing import Any

import requests

from config import settings


class EmailService:

    def send_email(
        self,
        to: str,
        otp: str,
        purpose: str,
    ) -> None:
        """
        Send an OTP email through the Google Apps Script email service.
        """

        payload: dict[str, Any] = {
            "recipient": to,
            "otp": otp,
            "purpose": purpose,
            "api_key": settings.email_api_key,
        }

        response = requests.post(
            settings.email_api_url,
            json=payload,
            timeout=60,
            allow_redirects=False,
        )

        if response.status_code != 302:
            raise RuntimeError(
                f"Email service failed with status {response.status_code}"
            )

    def send_verification_otp(
        self,
        to: str,
        otp: str,
    ) -> None:
        """
        Send an email verification OTP.
        """

        self.send_email(
            to=to,
            otp=otp,
            purpose="email_verification",
        )

    def send_password_reset_otp(
        self,
        to: str,
        otp: str,
    ) -> None:
        """
        Send a password reset OTP.
        """

        self.send_email(
            to=to,
            otp=otp,
            purpose="password_reset",
        )

    def send_account_deletion_otp(
        self,
        to: str,
        otp: str,
    ) -> None:
        """Send an account-deletion confirmation OTP."""
    
        self.send_email(
            to=to,
            otp=otp,
            purpose="account_deletion",
        )