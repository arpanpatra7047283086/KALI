from pymongo import AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase

from config import settings


class MongoDB:
    def __init__(self) -> None:
        self.client: AsyncMongoClient | None = None
        self.database: AsyncDatabase | None = None

    async def connect(self) -> None:
        self.client = AsyncMongoClient(
            settings.mongodb_uri,
            tz_aware=True,
        )

        # Verify the connection immediately.
        await self.client.admin.command("ping")

        self.database = self.client[settings.mongodb_database]

    async def close(self) -> None:
        if self.client is not None:
            await self.client.close()

            self.client = None
            self.database = None

    def get_database(self) -> AsyncDatabase:
        if self.database is None:
            raise RuntimeError("MongoDB is not connected.")

        return self.database


mongodb = MongoDB()