from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from pymongo.asynchronous.collection import AsyncCollection


class OTPRepository:

    def __init__(self, collection: AsyncCollection) -> None:
        self.collection = collection

    async def create(
        self,
        email: str,
        purpose: str,
        otp_hash: str,
        expires_at: datetime,
    ) -> dict[str, Any]:
        """
        Store a new OTP verification record.
        """

        now = datetime.now(timezone.utc)

        document = {
            "email": email,
            "purpose": purpose,
            "otp_hash": otp_hash,
            "expires_at": expires_at,
            "attempts": 0,
            "used": False,
            "created_at": now,
        }

        result = await self.collection.insert_one(document)

        document["_id"] = result.inserted_id

        return document

    async def get_latest(
        self,
        email: str,
        purpose: str,
    ) -> dict[str, Any] | None:
        """
        Retrieve the latest unused OTP for an email and purpose.
        """

        return await self.collection.find_one(
            {
                "email": email,
                "purpose": purpose,
                "used": False,
            },
            sort=[("created_at", -1)],
        )

    async def increment_attempts(
        self,
        otp_id: ObjectId,
    ) -> dict[str, Any] | None:
        """
        Atomically increment the OTP verification attempts.

        Returns the updated OTP record.
        """

        return await self.collection.find_one_and_update(
            {"_id": otp_id},
            {
                "$inc": {
                    "attempts": 1,
                }
            },
            return_document=True,
        )

    async def mark_used(
        self,
        otp_id: ObjectId,
    ) -> None:
        """
        Mark an OTP as successfully used.
        """

        await self.collection.update_one(
            {"_id": otp_id},
            {
                "$set": {
                    "used": True,
                }
            },
        )

    async def invalidate_previous(
        self,
        email: str,
        purpose: str,
    ) -> None:
        """
        Invalidate all existing unused OTPs for the
        specified email and purpose.
        """

        await self.collection.update_many(
            {
                "email": email,
                "purpose": purpose,
                "used": False,
            },
            {
                "$set": {
                    "used": True,
                }
            },
        )

    async def delete(
        self,
        otp_id: ObjectId,
    ) -> bool:
        """
        Delete an OTP record by ID.
        """
    
        result = await self.collection.delete_one(
            {"_id": otp_id}
        )
    
        return result.deleted_count == 1
    
    async def delete_for_email(self, email: str) -> int:
        """Delete all OTP records belonging to an email address."""
    
        result = await self.collection.delete_many(
            {"email": email}
        )
    
        return result.deleted_count