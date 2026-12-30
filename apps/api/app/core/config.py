import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[4] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    api_host: str = "0.0.0.0"
    api_port: int = 8000
    web_origin: str = "http://localhost:3000"
    storage_backend: Literal["memory", "postgres"] = "memory"
    database_url: str = "postgresql://qaagent:qaagent@localhost:5432/qaagent"
    paper_storage_dir: str = "storage/pdfs"

    openalex_mailto: str | None = None
    crossref_mailto: str | None = None
    semantic_scholar_api_key: str | None = None
    openai_api_key: str | None = None
    openai_chat_model: str = "gpt-5.6-terra"
    # Default LLM used when the web client does not pass an llm_config.
    # Any provider id from provider_templates() is valid (openai, qwen,
    # deepseek, zhipu, doubao, hunyuan, minimax, siliconflow, stepfun, xai,
    # mistral, moonshot, openrouter, ollama, ...). LLM_MODEL defaults to the
    # provider template's default model. LLM_API_KEY falls back to
    # OPENAI_API_KEY for the openai provider.
    llm_provider: str = "openai"
    llm_model: str | None = None
    llm_api_key: str | None = None
    llm_base_url: str | None = None
    llm_api_version: str | None = None

    request_timeout_seconds: float = 18.0
    max_search_results_per_source: int = 12
    embedding_provider: Literal[
        "openai",
        "qwen",
        "siliconflow",
        "zhipu",
        "openrouter",
        "custom_openai",
        "ollama",
        "hash",
    ] = "hash"
    embedding_model: str = "qwen3.7-text-embedding"
    embedding_base_url: str | None = None
    embedding_api_key: str | None = None
    embedding_dimensions: int = Field(default=1024, ge=64, le=3072)
    embedding_version: str = "v1"
    embedding_batch_size: int = Field(default=64, ge=1, le=256)
    max_upload_bytes: int = Field(default=25 * 1024 * 1024, ge=1024)
    max_download_bytes: int = Field(default=50 * 1024 * 1024, ge=1024)
    allow_private_urls: bool = False
    public_pdf_files: bool = True

    @computed_field
    @property
    def storage_path(self) -> Path:
        path = Path(self.paper_storage_dir)
        if not path.is_absolute():
            path = Path(__file__).resolve().parents[4] / path
        return path.resolve()


@lru_cache
def get_settings() -> Settings:
    if os.getenv("PAPERQA_OFFLINE") == "1" or os.getenv("PURPER_OFFLINE") == "1":
        return Settings(
            _env_file=None, storage_backend="memory", embedding_provider="hash",
            embedding_dimensions=1024, llm_api_key=None, openai_api_key=None,
            paper_storage_dir=".tmp/demo-pdfs", public_pdf_files=True,
        )
    return Settings()
