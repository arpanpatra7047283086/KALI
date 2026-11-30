from __future__ import annotations
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from pymongo.asynchronous.collection import AsyncCollection


class DocumentRepository:

    def __init__(self, collection: AsyncCollection) -> None:
        self.collection = collection

    async def create(
        self,
        document: dict[str, Any],
    ) -> dict[str, Any]:
        """
        Insert a new document metadata record into MongoDB.
        """

        result = await self.collection.insert_one(document)

        document["_id"] = result.inserted_id

        return document

    async def get_by_id(
        self,
        document_id: str,
        owner_id: str,
    ) -> dict[str, Any] | None:
        """
        Retrieve a document only if it belongs to the given user.
        """

        if not ObjectId.is_valid(document_id):
            return None

        if not ObjectId.is_valid(owner_id):
            return None

        return await self.collection.find_one(
            {
                "_id": ObjectId(document_id),
                "owner_id": ObjectId(owner_id),
            }
        )

    async def list(
        self,
        owner_id: str,
        skip: int = 0,
        limit: int = 20,
        status: str | None = None,
        search: str | None = None,
    ) -> list[dict[str, Any]]:
        """
        Return documents belonging to a specific user.

        Results are sorted newest-first.

        Optional status and text search filters are applied
        at the database level.
        """

        if not ObjectId.is_valid(owner_id):
            return []

        query: dict[str, Any] = {
            "owner_id": ObjectId(owner_id),
        }

        if status is not None:
            query["status"] = status

        if search:
            # TODO: Consider MongoDB Atlas Search if document volume grows significantly.
            # Current search is limited to metadata fields using case-insensitive regex.
            query["$or"] = [
                {
                    "title": {
                        "$regex": search,
                        "$options": "i",
                    }
                },
                {
                    "filename": {
                        "$regex": search,
                        "$options": "i",
                    }
                },
            ]

        cursor = (
            self.collection
            .find(query)
            .sort("created_at", -1)
            .skip(skip)
            .limit(limit)
        )

        return await cursor.to_list()

    async def update(
        self,
        document_id: str,
        owner_id: str,
        updates: dict[str, Any],
    ) -> dict[str, Any] | None:
        """
        Update a document belonging to the given user.
        """

        if not ObjectId.is_valid(document_id):
            return None

        if not ObjectId.is_valid(owner_id):
            return None

        updates["updated_at"] = datetime.now(timezone.utc)

        return await self.collection.find_one_and_update(
            {
                "_id": ObjectId(document_id),
                "owner_id": ObjectId(owner_id),
            },
            {"$set": updates},
            return_document=True,
        )

    async def delete(
        self,
        document_id: str,
        owner_id: str,
    ) -> dict[str, Any] | None:
        """
        Delete a document metadata record belonging to the user.

        GridFS deletion will be handled separately by GridFSRepository.
        """

        if not ObjectId.is_valid(document_id):
            return None

        if not ObjectId.is_valid(owner_id):
            return None

        return await self.collection.find_one_and_delete(
            {
                "_id": ObjectId(document_id),
                "owner_id": ObjectId(owner_id),
            }
        )

    async def count(
        self,
        owner_id: str,
        status: str | None = None,
        search: str | None = None,
    ) -> int:
        """
        Count documents belonging to a specific user.
    
        Optional status and text search filters are applied
        at the database level.
        """
    
        if not ObjectId.is_valid(owner_id):
            return 0
    
        query: dict[str, Any] = {
            "owner_id": ObjectId(owner_id),
        }
    
        if status is not None:
            query["status"] = status
    
        if search:
            query["$or"] = [
                {
                    "title": {
                        "$regex": search,
                        "$options": "i",
                    }
                },
                {
                    "filename": {
                        "$regex": search,
                        "$options": "i",
                    }
                },
            ]
    
        return await self.collection.count_documents(query)
    
    async def total_size(self, owner_id: str) -> int:
        """
        Calculate the total raw file size stored for the user.

        This is used by the upload quota check before a new file is
        written to GridFS.
        """

        if not ObjectId.is_valid(owner_id):
            return 0

        cursor = await self.collection.aggregate(
            [
                {
                    "$match": {
                        "owner_id": ObjectId(owner_id),
                    }
                },
                {
                    "$group": {
                        "_id": None,
                        "total": {"$sum": "$size"},
                    }
                },
            ]
        )

        rows = await cursor.to_list(length=1)
        return int(rows[0]["total"]) if rows else 0

    async def usage(self, owner_id: str) -> dict[str, Any]:
        """Return document count, storage usage, and status counts for a user."""

        if not ObjectId.is_valid(owner_id):
            return {
                "document_count": 0,
                "total_size": 0,
                "status_counts": {},
            }

        cursor = await self.collection.aggregate(
            [
                {
                    "$match": {
                        "owner_id": ObjectId(owner_id),
                    }
                },
                {
                    "$group": {
                        "_id": None,
                        "document_count": {"$sum": 1},
                        "total_size": {"$sum": "$size"},
                        "statuses": {"$push": "$status"},
                    }
                },
            ]
        )

        rows = await cursor.to_list(length=1)

        if not rows:
            return {
                "document_count": 0,
                "total_size": 0,
                "status_counts": {},
            }

        status_counts: dict[str, int] = {}

        for status in rows[0].get("statuses", []):
            if status is not None:
                status_counts[status] = status_counts.get(status, 0) + 1

        return {
            "document_count": int(rows[0]["document_count"]),
            "total_size": int(rows[0].get("total_size", 0)),
            "status_counts": status_counts,
        }

    # TODO: Consider MongoDB Atlas Search if document volume grows significantly.
    # The current implementation uses metadata-level search only.
    
    async def list_all_by_owner(
        self,
        owner_id: str,
    ) -> list[dict[str, Any]]:
        """Return all document metadata records owned by a user."""
    
        if not ObjectId.is_valid(owner_id):
            return []
    
        cursor = self.collection.find(
            {"owner_id": ObjectId(owner_id)}
        )
    
        return [document async for document in cursor]
    
    
    async def delete_all_by_owner(self, owner_id: str) -> int:
        """Delete all document metadata records owned by a user."""
    
        if not ObjectId.is_valid(owner_id):
            return 0
    
        result = await self.collection.delete_many(
            {"owner_id": ObjectId(owner_id)}
        )
    
        return result.deleted_count