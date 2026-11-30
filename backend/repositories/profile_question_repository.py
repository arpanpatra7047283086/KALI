from typing import Any

from pymongo.asynchronous.collection import AsyncCollection


class ProfileQuestionRepository:
    def __init__(self, collection: AsyncCollection) -> None:
        self.collection = collection

    async def list_active(self) -> list[dict[str, Any]]:
        cursor = self.collection.find({"active": True}).sort("order", 1)
        return await cursor.to_list(length=None)

    async def get_active_by_keys(
        self,
        keys: list[str],
    ) -> list[dict[str, Any]]:
        cursor = self.collection.find(
            {
                "active": True,
                "key": {"$in": keys},
            }
        )
        return await cursor.to_list(length=None)
