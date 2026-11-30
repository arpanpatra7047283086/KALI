import hashlib
import logging
import time
from typing import BinaryIO, Any

import requests

from config import settings
from core.exceptions import CloudinaryNotConfiguredError, CloudinaryUploadError


logger = logging.getLogger(__name__)


class CloudinaryService:
    """Small signed-upload client for Cloudinary profile images."""

    def _ensure_configured(self) -> None:
        if not all(
            (
                settings.cloudinary_cloud_name,
                settings.cloudinary_api_key,
                settings.cloudinary_api_secret,
            )
        ):
            raise CloudinaryNotConfiguredError()

    def _signature(self, params: dict[str, Any]) -> str:
        serialized = "&".join(
            f"{key}={params[key]}"
            for key in sorted(params)
            if params[key] is not None
        )

        return hashlib.sha1(
            f"{serialized}{settings.cloudinary_api_secret}".encode("utf-8")
        ).hexdigest()

    def upload_avatar(
        self,
        file: BinaryIO,
        filename: str,
        mime_type: str,
        owner_id: str,
    ) -> dict[str, Any]:
        self._ensure_configured()

        timestamp = int(time.time())
        public_id = f"{owner_id}-{timestamp}"
        params = {
            "folder": settings.cloudinary_avatar_folder,
            "public_id": public_id,
            "timestamp": timestamp,
        }

        url = (
            f"https://api.cloudinary.com/v1_1/"
            f"{settings.cloudinary_cloud_name}/image/upload"
        )

        try:
            response = requests.post(
                url,
                data={
                    **params,
                    "api_key": settings.cloudinary_api_key,
                    "signature": self._signature(params),
                },
                files={
                    "file": (filename, file, mime_type),
                },
                timeout=60,
            )
        except requests.RequestException as exc:
            logger.exception("Cloudinary avatar upload request failed.")
            raise CloudinaryUploadError() from exc

        if response.status_code != 200:
            logger.error(
                "Cloudinary avatar upload failed with status %s.",
                response.status_code,
            )
            raise CloudinaryUploadError()

        try:
            payload = response.json()
        except ValueError as exc:
            raise CloudinaryUploadError() from exc

        if not payload.get("public_id") or not payload.get("secure_url"):
            raise CloudinaryUploadError()

        return payload

    def delete_avatar(self, public_id: str) -> bool:
        self._ensure_configured()

        timestamp = int(time.time())
        params = {
            "invalidate": "true",
            "public_id": public_id,
            "timestamp": timestamp,
        }

        url = (
            f"https://api.cloudinary.com/v1_1/"
            f"{settings.cloudinary_cloud_name}/image/destroy"
        )

        try:
            response = requests.post(
                url,
                data={
                    **params,
                    "api_key": settings.cloudinary_api_key,
                    "signature": self._signature(params),
                },
                timeout=60,
            )
        except requests.RequestException:
            logger.exception("Cloudinary avatar deletion request failed.")
            return False

        if response.status_code != 200:
            logger.error(
                "Cloudinary avatar deletion failed with status %s.",
                response.status_code,
            )
            return False

        return True
