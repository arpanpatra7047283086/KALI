from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from pymongo.asynchronous.collection import AsyncCollection

from schemas.profile import default_user_profile


class UserRepository:

    def __init__(self, collection: AsyncCollection) -> None:
        self.collection = collection

    async def create(
        self,
        name: str,
        email: str,
        password_hash: str,
    ) -> dict[str, Any]:

        now = datetime.now(timezone.utc)

        document = {
            "name": name,
            "email": email,
            "password_hash": password_hash,
            "email_verified": False,
            "is_active": False,
            "profile": default_user_profile(),
            "created_at": now,
            "updated_at": now,
        }

        result = await self.collection.insert_one(document)

        document["_id"] = result.inserted_id

        return document

    async def get_by_email(
        self,
        email: str,
    ) -> dict[str, Any] | None:

        return await self.collection.find_one(
            {"email": email}
        )

    async def get_by_id(
        self,
        user_id: str,
    ) -> dict[str, Any] | None:

        if not ObjectId.is_valid(user_id):
            return None

        return await self.collection.find_one(
            {"_id": ObjectId(user_id)}
        )

    async def exists_by_email(
        self,
        email: str,
    ) -> bool:

        user = await self.collection.find_one(
            {"email": email},
            {"_id": 1},
        )

        return user is not None
    
    async def verify_email(
        self,
        user_id: str,
    ) -> dict[str, Any] | None:
        """
        Mark a user's email as verified and activate the account.
        """

        if not ObjectId.is_valid(user_id):
            return None

        return await self.collection.find_one_and_update(
            {"_id": ObjectId(user_id)},
            {
                "$set": {
                    "email_verified": True,
                    "is_active": True,
                    "updated_at": datetime.now(timezone.utc),
                }
            },
            return_document=True,
        )
    
    async def update_registration(
        self,
        user_id: str,
        name: str,
        password_hash: str,
    ) -> dict[str, Any] | None:
        """
        Update registration details for an unverified account.
        """

        if not ObjectId.is_valid(user_id):
            return None

        return await self.collection.find_one_and_update(
            {
                "_id": ObjectId(user_id),
                "email_verified": False,
            },
            {
                "$set": {
                    "name": name,
                    "password_hash": password_hash,
                    "updated_at": datetime.now(timezone.utc),
                }
            },
            return_document=True,
        )

    async def update_password(
        self,
        user_id: str,
        password_hash: str,
    ) -> dict[str, Any] | None:
        """
        Update a user's password.
        """

        if not ObjectId.is_valid(user_id):
            return None

        return await self.collection.find_one_and_update(
            {"_id": ObjectId(user_id)},
            {
                "$set": {
                    "password_hash": password_hash,
                    "updated_at": datetime.now(timezone.utc),
                }
            },
            return_document=True,
        )

    async def update(
        self,
        user_id: str,
        updates: dict[str, Any],
    ) -> dict[str, Any] | None:

        updates["updated_at"] = datetime.now(timezone.utc)

        result = await self.collection.find_one_and_update(
            {"_id": ObjectId(user_id)},
            {"$set": updates},
            return_document=True,
        )

        return result
    
    async def delete(
        self,
        user_id: str,
    ) -> bool:
        """
        Delete a user by ID.
        """
    
        if not ObjectId.is_valid(user_id):
            return False
    
        result = await self.collection.delete_one(
            {"_id": ObjectId(user_id)}
        )
    
        return result.deleted_count == 1
    async def get_profile(
        self,
        user_id: str,
    ) -> dict[str, Any] | None:
        """Return a user's embedded profile, creating a default shape in memory when missing."""

        user = await self.get_by_id(user_id)

        if user is None:
            return None

        return user.get("profile") or default_user_profile()

    async def update_profile(
        self,
        user_id: str,
        profile: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Replace the embedded profile for a user."""

        if not ObjectId.is_valid(user_id):
            return None

        return await self.collection.find_one_and_update(
            {"_id": ObjectId(user_id)},
            {
                "$set": {
                    "profile": profile,
                    "updated_at": datetime.now(timezone.utc),
                }
            },
            return_document=True,
        )