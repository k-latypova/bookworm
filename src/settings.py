from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "BookWorm"
    files_path: str = "./books"
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/bookai"
    vector_store_path: str = "./vec_storage"
    chroma_host: str | None = None
    chroma_port: int = 8001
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
