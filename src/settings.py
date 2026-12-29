from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "BookWorm"
    files_path: str = "./books"
    max_upload_bytes: int = Field(100 * 1024 * 1024, gt=0)
    max_docx_expanded_bytes: int = Field(200 * 1024 * 1024, gt=0)
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/bookai"
    vector_store_path: str = "./vec_storage"
    chroma_host: str | None = None
    chroma_port: int = 8001
    rag_init_timeout_seconds: float = Field(120, gt=0, allow_inf_nan=False)
    retrieval_timeout_seconds: float = Field(30, gt=0, allow_inf_nan=False)
    cohere_timeout_seconds: float = Field(15, gt=0, allow_inf_nan=False)
    anthropic_timeout_seconds: float = Field(60, gt=0, allow_inf_nan=False)
    chat_history_max_messages: int = Field(8, ge=0)
    chat_history_max_chars_per_message: int = Field(2000, gt=0)
    vector_collection_name: str = "books"
    HF_TOKEN: str | None = None
    ANTHROPIC_API_KEY: str | None = None
    anthropic_model: str = "claude-haiku-5-5"
    COHERE_API_KEY: str | None = None
    rag_backend: str = "langchain"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings
