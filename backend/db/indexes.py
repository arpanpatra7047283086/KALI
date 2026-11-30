from pymongo import ASCENDING


async def create_document_indexes(database) -> None:
    """
    Create indexes required by the documents collection.

    Indexes are created once by MongoDB if they do not already exist,
    so calling this during application startup is safe.
    """

    documents = database["documents"]

    # Every document belongs to a user.
    # This index makes ownership-based queries efficient.
    await documents.create_index(
        [("owner_id", ASCENDING)]
    )

    # Used for listing a user's documents in newest-first order.
    await documents.create_index(
        [
            ("owner_id", ASCENDING),
            ("created_at", ASCENDING),
        ]
    )

    # Used when filtering a user's documents by processing status.
    await documents.create_index(
        [
            ("owner_id", ASCENDING),
            ("status", ASCENDING),
        ]
    )

    # Automatically remove expired OTP records.
    await database["otp_verifications"].create_index(
        [("expires_at", ASCENDING)],
        expireAfterSeconds=0,
    )

    # Automatically remove expired password-reset tokens.
    await database["password_reset_tokens"].create_index(
        [("expires_at", ASCENDING)],
        expireAfterSeconds=0,
    )

    await database["password_reset_tokens"].create_index(
        [("token_hash", ASCENDING)],
        unique=True,
    )


async def create_chat_indexes(database) -> None:
    chats = database["chats"]
    await chats.create_index(
        [
            ("owner_id", ASCENDING),
            ("updated_at", ASCENDING),
        ]
    )
