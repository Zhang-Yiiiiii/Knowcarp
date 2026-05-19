"""Application configuration loaded from environment variables."""

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Runtime settings for the API, index, and model integrations."""

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_name: str = "KnowCarp Campus QA"
    app_env: str = "development"

    raw_data_dir: Path = Field(default=ROOT_DIR / "data" / "raw")
    index_dir: Path = Field(default=ROOT_DIR / "data" / "index")
    eval_dir: Path = Field(default=ROOT_DIR / "eval")
    logs_dir: Path = Field(default=ROOT_DIR / "logs")

    openai_api_key: str | None = Field(default=None, validation_alias="API_KEY")
    openai_model: str = Field(default="gpt-5-nano", validation_alias="MODEL")
    openai_base_url: str | None = Field(default=None, validation_alias="API_BASE")
    embedding_model: str = "BAAI/bge-small-zh-v1.5"

    chunk_size: int = 512
    chunk_overlap: int = 64
    similarity_top_k: int = 4
    collection_name: str = "campus_knowledge"


settings = Settings()
