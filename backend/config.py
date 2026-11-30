from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str
    app_env: str = "development"
    debug: bool = False
    loadbalancer_url: str

    mongodb_uri: str
    mongodb_database: str

    jwt_secret_key: str
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7

    email_api_url: str
    email_api_key: str

    cloudinary_cloud_name: str | None = None
    cloudinary_api_key: str | None = None
    cloudinary_api_secret: str | None = None
    cloudinary_avatar_folder: str = "upolabdhi/avatars"

    otp_expire_minutes: int = 10
    otp_max_attempts: int = 5
    otp_resend_cooldown_seconds: int = 60
    password_reset_token_expire_minutes: int = 10

    # Gemini (embeddings + generation)
    gemini_api_key: str
    gemini_embedding_model: str = "gemini-embedding-001"
    gemini_embedding_dimensions: int = 768
    gemini_generation_model: str = "gemini-3.5-flash-lite"

    # Pinecone (hybrid vector storage)
    pinecone_api_key: str
    pinecone_index_name: str
    pinecone_cloud: str = "aws"
    pinecone_region: str = "us-east-1"

    # Hugging Face Inference API (reranking)
    huggingface_api_key: str
    hf_reranker_model: str = "BAAI/bge-reranker-v2-m3"
    reranker_timeout_seconds: int = 10

    # Chunking
    chunk_size_tokens: int = 400
    chunk_overlap_tokens: int = 60

    # Retrieval
    hybrid_alpha: float = 0.5
    retrieval_top_k: int = 20
    rerank_top_k: int = 5

    # Conversational memory
    memory_history_turns: int = 6

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


settings = Settings()