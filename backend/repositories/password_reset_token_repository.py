from datetime import datetime, timezone
from typing import Any

from pymongo.asynchronous.collection import AsyncCollection


class PasswordResetTokenRepository:

    def __init__(self, collection: AsyncCollection) -> None:
        self.collection = collection

    async def create(
        self,
        token_hash: str,
        user_id: str,
        expires_at: datetime,
    ) -> dict[str, Any]:
        """
        Store a hashed password-reset token.
        """

        now = datetime.now(timezone.utc)

        document = {
            "token_hash": token_hash,
            "user_id": user_id,
            "expires_at": expires_at,
            "used": False,
            "created_at": now,
        }

        result = await self.collection.insert_one(document)

        document["_id"] = result.inserted_id

        return document

    async def consume(
        self,
        token_hash: str,
    ) -> dict[str, Any] | None:
        return await self.collection.find_one_and_update(
            {
                "token_hash": token_hash,
                "used": False,
                "expires_at": {
                    "$gt": datetime.now(timezone.utc),
                },
            },
            {
                "$set": {
                    "used": True,
                    "used_at": datetime.now(timezone.utc),
                }
            },
            return_document=True,
        )

    async def invalidate_previous(
        self,
        user_id: str,
    ) -> None:
        await self.collection.update_many(
            {
                "user_id": user_id,
                "used": False,
            },
            {
                "$set": {
                    "used": True,
                }
            },
        )

    async def delete_for_user(self, user_id: str) -> int:
        """Delete all password-reset tokens belonging to a user."""
    
        result = await self.collection.delete_many(
            {"user_id": user_id}
        )
    
        return result.deleted_count