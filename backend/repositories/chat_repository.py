import uuid
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from pymongo.asynchronous.collection import AsyncCollection


class ChatRepository:
    """
    Persistence for chats, following the team's chat document spec: one
    document per chat in a single `chats` collection, with `messages`
    (each carrying its own `citations`) embedded directly inside it —
    no separate messages collection.

    IDs: the Mongo `_id` is the chat's real identity (used for
    owner-scoped lookups, exactly like DocumentRepository), but each
    message within `messages` carries its own `message_id` (a UUID
    string) since messages aren't top-level Mongo documents and have no
    `_id` of their own to key off of.
    """

    def __init__(self, collection: AsyncCollection) -> None:
        self.collection = collection

    # -- Chats -----------------------------------------------------------

    async def create_chat(
        self,
        owner_id: str,
        title: str,
        document_ids: list[str] | None,
    ) -> dict[str, Any] | None:
        if not ObjectId.is_valid(owner_id):
            return None

        now = datetime.now(timezone.utc)

        chat = {
            "owner_id": ObjectId(owner_id),
            "title": title,
            "document_ids": document_ids or [],
            "messages": [],
            "created_at": now,
            "updated_at": now,
        }

        result = await self.collection.insert_one(chat)
        chat["_id"] = result.inserted_id

        return chat

    async def get_chat(
        self,
        chat_id: str,
        owner_id: str,
    ) -> dict[str, Any] | None:
        if not ObjectId.is_valid(chat_id) or not ObjectId.is_valid(owner_id):
            return None

        return await self.collection.find_one(
            {"_id": ObjectId(chat_id), "owner_id": ObjectId(owner_id)}
        )

    async def update_chat_title(
        self,
        chat_id: str,
        owner_id: str,
        title: str,
    ) -> dict[str, Any] | None:
        if not ObjectId.is_valid(chat_id) or not ObjectId.is_valid(owner_id):
            return None

        return await self.collection.find_one_and_update(
            {
                "_id": ObjectId(chat_id),
                "owner_id": ObjectId(owner_id),
            },
            {
                "$set": {
                    "title": title,
                    "updated_at": datetime.now(timezone.utc),
                }
            },
            return_document=True,
        )

    async def list_chats(
        self,
        owner_id: str,
        page: int = 1,
        limit: int = 20,
    ) -> tuple[list[dict[str, Any]], int]:
        if not ObjectId.is_valid(owner_id):
            return [], 0

        query = {"owner_id": ObjectId(owner_id)}
        skip = (page - 1) * limit

        cursor = (
            self.collection.find(query, {"messages": {"$slice": 0}})
            .sort("updated_at", -1)
            .skip(skip)
            .limit(limit)
        )

        chats = await cursor.to_list(length=limit)
        total = await self.collection.count_documents(query)

        return chats, total

    async def update_title(
        self,
        chat_id: str,
        owner_id: str,
        title: str,
    ) -> None:
        """
        Rename a chat -- used by the auto-title background task to
        replace the "New chat" placeholder once a title has been
        generated from the session's first message.
        """

        if not ObjectId.is_valid(chat_id) or not ObjectId.is_valid(owner_id):
            return

        await self.collection.update_one(
            {"_id": ObjectId(chat_id), "owner_id": ObjectId(owner_id)},
            {
                "$set": {
                    "title": title,
                    "updated_at": datetime.now(timezone.utc),
                }
            },
        )

    async def delete_chat(
        self,
        chat_id: str,
        owner_id: str,
    ) -> bool:
        if not ObjectId.is_valid(chat_id) or not ObjectId.is_valid(owner_id):
            return False

        result = await self.collection.delete_one(
            {"_id": ObjectId(chat_id), "owner_id": ObjectId(owner_id)}
        )

        return result.deleted_count == 1

    # -- Messages (embedded) ----------------------------------------------

    async def add_message(
        self,
        chat_id: ObjectId,
        role: str,
        content: str,
        citations: list[dict[str, Any]] | None = None,
        is_answerable: bool | None = None,
    ) -> dict[str, Any]:
        """
        Append a message to a chat's embedded `messages` array and bump
        `updated_at` in the same atomic update. Returns the message that
        was appended (with its generated `message_id`), not the whole
        chat document, so the caller doesn't need to re-fetch or scan
        the array to find what was just added.
        """

        message = {
            "message_id": str(uuid.uuid4()),
            "role": role,
            "content": content,
            "citations": citations or [],
            "created_at": datetime.now(timezone.utc),
        }

        if is_answerable is not None:
            message["is_answerable"] = is_answerable


        await self.collection.update_one(
            {"_id": chat_id},
            {
                "$push": {"messages": message},
                "$set": {"updated_at": datetime.now(timezone.utc)},
            },
        )

        return message

    async def get_recent_messages(
        self,
        chat_id: ObjectId,
        limit: int,
    ) -> list[dict[str, Any]]:
        """
        Fetch only the most recent `limit` messages from a chat's
        embedded array, in chronological order, for use as conversational
        memory context. Uses a negative $slice projection so MongoDB
        returns only the tail of the array rather than the whole
        document, which matters once a chat has a long history.
        """

        chat = await self.collection.find_one(
            {"_id": chat_id},
            {"messages": {"$slice": -limit}},
        )

        if chat is None:
            return []

        return chat.get("messages", [])

    async def list_messages(
        self,
        chat_id: str,
        owner_id: str,
    ) -> list[dict[str, Any]]:
        chat = await self.get_chat(chat_id, owner_id)

        if chat is None:
            return []

        return chat.get("messages", [])