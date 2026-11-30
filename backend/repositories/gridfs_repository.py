from typing import BinaryIO, Any

from bson import ObjectId
from gridfs import AsyncGridFSBucket
from pymongo.asynchronous.database import AsyncDatabase

from gridfs.errors import NoFile

class GridFSRepository:

    def __init__(self, database: AsyncDatabase) -> None:
        self.bucket = AsyncGridFSBucket(database)

    async def upload(
        self,
        file: BinaryIO,
        filename: str,
        metadata: dict[str, Any] | None = None,
    ) -> ObjectId:
        """
        Store a file in MongoDB GridFS.
    
        GridFS generates and returns the file ID.
        """
    
        return await self.bucket.upload_from_stream(
            filename,
            file,
            metadata=metadata,
        )

    async def download(
        self,
        file_id: str | ObjectId,
    ):
        """
        Retrieve a file from GridFS.

        Returns None if the file does not exist.
        The caller is responsible for consuming the returned stream.
        """

        if isinstance(file_id, str):
            if not ObjectId.is_valid(file_id):
                return None

            file_id = ObjectId(file_id)

        try:
            return await self.bucket.open_download_stream(file_id)
        except NoFile:
            return None

    async def delete(
        self,
        file_id: str | ObjectId,
    ) -> bool:
        """
        Delete a file from GridFS.
        """

        if isinstance(file_id, str):
            if not ObjectId.is_valid(file_id):
                return False

            file_id = ObjectId(file_id)

        try:
            await self.bucket.delete(file_id)
            return True
        except Exception as exc:
            print(f"GridFS deletion failed: {exc}")
            return False