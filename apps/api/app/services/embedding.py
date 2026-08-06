"""Embedding providers for paper chunk indexing and retrieval.

Supported providers:
- qwen: Alibaba Cloud DashScope native text-embedding API (official endpoint
  ``/api/v1/services/embeddings/text-embedding/text-embedding``).
- openai / siliconflow / zhipu / openrouter / custom_openai:
  any OpenAI-compatible ``/v1/embeddings`` endpoint (base_url + api_key).
- ollama: local models served by an Ollama instance (native ``/api/embed``).
- hash: deterministic offline placeholder for tests and explicit offline runs.
"""

import hashlib
import logging
import math
import re
from collections.abc import Sequence
from typing import Protocol

import httpx

from app.core.config import Settings

logger = logging.getLogger(__name__)

TOKEN_RE = re.compile(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]")

# Official DashScope native text-embedding endpoint. qwen3.7-text-embedding
# and the text-embedding-v3/v4 family are called through this endpoint rather
# than the OpenAI-compatible /v1/embeddings route.
DASHSCOPE_NATIVE_EMBEDDING_URL = (
    "https://dashscope.aliyuncs.com/api/v1/services/embeddings/text-embedding/text-embedding"
)

EMBEDDING_BASE_URLS: dict[str, str] = {
    "openai": "https://api.openai.com/v1",
    # Used only when the user explicitly sets EMBEDDING_BASE_URL to a proxy that
    # speaks OpenAI-compatible /v1/embeddings. The default qwen path is the
    # DashScope native endpoint above.
    "qwen": "https://dashscope.aliyuncs.com/compatible-mode/v1",
    "siliconflow": "https://api.siliconflow.cn/v1",
    "zhipu": "https://open.bigmodel.cn/api/paas/v4",
    "openrouter": "https://openrouter.ai/api/v1",
    "custom_openai": "",
    "ollama": "http://localhost:11434",
}

# Maximum number of texts per API request. DashScope compatible-mode caps rows:
# qwen3.7-text-embedding allows 20, text-embedding-v3/v4 allow 10, so qwen uses
# 10 to stay safe across the whole family.
EMBEDDING_MAX_BATCH: dict[str, int] = {
    "openai": 2048,
    "qwen": 10,
    "siliconflow": 32,
    "zhipu": 16,
    "openrouter": 32,
    "custom_openai": 64,
}


def tokenize(text: str) -> list[str]:
    return [token.lower() for token in TOKEN_RE.findall(text)]


def stable_embedding(text: str, dimensions: int = 384) -> list[float]:
    """Deterministic local embedding for offline development and tests."""
    vector = [0.0] * dimensions
    for token in tokenize(text):
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        index = int.from_bytes(digest[:4], "big") % dimensions
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        weight = 1.0 + (digest[5] / 255.0)
        vector[index] += sign * weight
    norm = math.sqrt(sum(value * value for value in vector)) or 1.0
    return [value / norm for value in vector]


class EmbeddingProvider(Protocol):
    model: str
    dimensions: int
    version: str

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...

    async def embed_query(self, text: str) -> list[float]: ...


class HashEmbeddingProvider:
    """Deterministic provider for unit tests and explicitly offline development."""

    def __init__(self, dimensions: int = 384, version: str = "test") -> None:
        self.model = "stable-hash"
        self.dimensions = dimensions
        self.version = version

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [stable_embedding(text, self.dimensions) for text in texts]

    async def embed_query(self, text: str) -> list[float]:
        return stable_embedding(text, self.dimensions)


class OpenAICompatibleEmbeddingProvider:
    """Embeddings through any OpenAI-compatible ``/v1/embeddings`` endpoint.

    Covers OpenAI, Alibaba Cloud DashScope (Qwen), SiliconFlow, Zhipu GLM,
    OpenRouter, and arbitrary custom endpoints via ``EMBEDDING_BASE_URL``.
    """

    def __init__(self, settings: Settings, provider: str) -> None:
        base_url = (settings.embedding_base_url or EMBEDDING_BASE_URLS[provider]).rstrip("/")
        if not base_url:
            raise ValueError("EMBEDDING_BASE_URL is required when EMBEDDING_PROVIDER=custom_openai.")
        api_key = settings.embedding_api_key
        if provider == "openai" and not api_key:
            api_key = settings.openai_api_key
        if not api_key:
            raise ValueError(f"EMBEDDING_API_KEY is required for EMBEDDING_PROVIDER={provider}.")
        from langchain_openai import OpenAIEmbeddings

        self.provider = provider
        self.model = settings.embedding_model
        self.dimensions = settings.embedding_dimensions
        self.version = settings.embedding_version
        self.base_url = base_url
        max_batch = min(settings.embedding_batch_size, EMBEDDING_MAX_BATCH.get(provider, 64))
        self._embeddings = OpenAIEmbeddings(
            model=self.model,
            dimensions=self.dimensions,
            api_key=api_key,
            base_url=base_url,
            chunk_size=max_batch,
            request_timeout=settings.request_timeout_seconds,
            max_retries=2,
        )

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return await self._embeddings.aembed_documents(list(texts))

    async def embed_query(self, text: str) -> list[float]:
        return await self._embeddings.aembed_query(text)


class DashScopeEmbeddingProvider:
    """Qwen text embeddings through the official DashScope native API.

    Request shape matches the official curl example:

        POST https://dashscope.aliyuncs.com/api/v1/services/embeddings/
            text-embedding/text-embedding
        {"model": "qwen3.7-text-embedding", "input": {"texts": [...]}}

    parameters.dimension is only sent for models that explicitly support
    Matryoshka dimension control (text-embedding-v3/v4). Other models return
    their native dimension, so EMBEDDING_DIMENSIONS must match the model.
    """

    def __init__(self, settings: Settings) -> None:
        api_key = settings.embedding_api_key
        if not api_key:
            raise ValueError("EMBEDDING_API_KEY is required for EMBEDDING_PROVIDER=qwen (DashScope).")
        self.provider = "qwen"
        self.model = settings.embedding_model
        self.dimensions = settings.embedding_dimensions
        self.version = settings.embedding_version
        # EMBEDDING_BASE_URL is the DashScope host root (e.g.
        # https://dashscope.aliyuncs.com) or an already-full native endpoint.
        # The native path is appended automatically for the host form.
        raw_base = (settings.embedding_base_url or "https://dashscope.aliyuncs.com").rstrip("/")
        if "/api/v1/services/embeddings/" in raw_base:
            self.base_url = raw_base
        else:
            self.base_url = (
                raw_base + "/api/v1/services/embeddings/text-embedding/text-embedding"
            )
        self.max_batch = min(settings.embedding_batch_size, EMBEDDING_MAX_BATCH.get("qwen", 10))
        self._api_key = api_key
        self._supports_dimension = bool(re.fullmatch(r"text-embedding-v[34]", self.model))

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return await self._embed(texts)

    async def embed_query(self, text: str) -> list[float]:
        return (await self._embed([text]))[0]

    async def _embed(self, texts: Sequence[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        for start in range(0, len(texts), self.max_batch):
            batch = list(texts[start : start + self.max_batch])
            payload: dict[str, object] = {"model": self.model, "input": {"texts": batch}}
            if self._supports_dimension:
                payload["parameters"] = {"dimension": self.dimensions}
            data = await _post_json(self.base_url, headers, payload)
            embeddings = data.get("output", {}).get("embeddings")
            if not isinstance(embeddings, list):
                raise ValueError("DashScope embedding response is missing output.embeddings.")
            for item in embeddings:
                vector = item.get("embedding")
                if not isinstance(vector, list):
                    raise ValueError("DashScope embedding response item is missing embedding.")
                vectors.append(validate_embedding(vector, self.dimensions))
        return vectors


class OllamaEmbeddingProvider:
    """Local embeddings served by an Ollama instance (native ``/api/embed``).

    The ``dimensions`` request parameter is passed through when the installed
    ``langchain-ollama`` supports it, which lets Matryoshka-trained models such
    as ``qwen3-embedding:4b`` emit exactly ``EMBEDDING_DIMENSIONS`` (e.g. 1024).
    Older Ollama servers (< 0.11) ignore or reject the parameter; upgrade Ollama
    for dimension control, or use a model whose native dimension matches the
    configured ``EMBEDDING_DIMENSIONS``.
    """

    def __init__(self, settings: Settings) -> None:
        from langchain_ollama import OllamaEmbeddings

        self.provider = "ollama"
        self.model = settings.embedding_model
        self.dimensions = settings.embedding_dimensions
        self.version = settings.embedding_version
        self.base_url = (settings.embedding_base_url or EMBEDDING_BASE_URLS["ollama"]).rstrip("/")

        kwargs: dict[str, object] = {"model": self.model, "base_url": self.base_url}
        if "dimensions" in getattr(OllamaEmbeddings, "model_fields", {}):
            kwargs["dimensions"] = self.dimensions
        self._embeddings = OllamaEmbeddings(**kwargs)

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return await self._embeddings.aembed_documents(list(texts))

    async def embed_query(self, text: str) -> list[float]:
        return await self._embeddings.aembed_query(text)


def create_embedding_provider(settings: Settings) -> EmbeddingProvider:
    provider = settings.embedding_provider
    if provider == "hash":
        return HashEmbeddingProvider(settings.embedding_dimensions, settings.embedding_version)
    if provider == "qwen":
        # A base URL pointing at an OpenAI-compatible endpoint (/v1 or
        # compatible-mode) opts into that mode; a host root or no base URL
        # uses the DashScope native text-embedding API.
        base_url = (settings.embedding_base_url or "").rstrip("/")
        if base_url.endswith("/v1") or "/compatible-mode/" in base_url:
            return OpenAICompatibleEmbeddingProvider(settings, provider)
        return DashScopeEmbeddingProvider(settings)
    if settings.embedding_dimensions != 1024:
        logger.warning(
            "EMBEDDING_DIMENSIONS=%s does not match the active pgvector schema (vector(1024)). "
            "Update infra/migrations/*.sql (vector(1024)) and reindex before using Postgres storage.",
            settings.embedding_dimensions,
        )
    if provider == "ollama":
        return OllamaEmbeddingProvider(settings)
    if provider in EMBEDDING_BASE_URLS:
        return OpenAICompatibleEmbeddingProvider(settings, provider)
    raise ValueError(f"Unsupported embedding provider: {provider}")


# Backwards-compatible alias.
OpenAIEmbeddingProvider = OpenAICompatibleEmbeddingProvider


def validate_embedding(vector: Sequence[float], dimensions: int) -> list[float]:
    if len(vector) != dimensions:
        raise ValueError(f"Embedding dimension mismatch: expected {dimensions}, got {len(vector)}.")
    return list(vector)


async def _post_json(url: str, headers: dict[str, str], payload: dict[str, object]) -> dict[str, object]:
    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.post(url, headers=headers, json=payload)
    if response.status_code >= 400:
        raise ValueError(
            f"DashScope returned HTTP {response.status_code}: {response.text[:200]}"
        )
    return response.json()


def cosine_similarity(left: list[float], right: list[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    return sum(a * b for a, b in zip(left, right, strict=False))


def keyword_overlap(query: str, text: str) -> float:
    query_tokens = set(tokenize(query))
    if not query_tokens:
        return 0.0
    text_tokens = set(tokenize(text))
    return len(query_tokens & text_tokens) / len(query_tokens)
