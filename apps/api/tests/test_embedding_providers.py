"""Tests for embedding provider configuration and factory wiring."""

import json

import httpx
import pytest
import respx

from app.core.config import Settings
from app.services.embedding import (
    DASHSCOPE_NATIVE_EMBEDDING_URL,
    EMBEDDING_BASE_URLS,
    DashScopeEmbeddingProvider,
    HashEmbeddingProvider,
    OllamaEmbeddingProvider,
    OpenAICompatibleEmbeddingProvider,
    create_embedding_provider,
)


def _settings(**kwargs) -> Settings:
    """Build Settings isolated from the local .env so tests are hermetic."""
    return Settings(_env_file=None, **kwargs)


def test_settings_default_to_offline(monkeypatch) -> None:
    for name in ("EMBEDDING_PROVIDER", "EMBEDDING_MODEL", "EMBEDDING_DIMENSIONS"):
        monkeypatch.delenv(name, raising=False)
    settings = _settings()
    assert isinstance(create_embedding_provider(settings), HashEmbeddingProvider)
    assert settings.embedding_model == "qwen3.7-text-embedding"
    assert settings.embedding_dimensions == 1024


def test_embedding_dimensions_are_configurable() -> None:
    settings = _settings(embedding_dimensions=1024)
    assert settings.embedding_dimensions == 1024


def test_hash_provider() -> None:
    provider = create_embedding_provider(_settings(embedding_provider="hash"))
    assert isinstance(provider, HashEmbeddingProvider)
    assert provider.model == "stable-hash"


@pytest.mark.parametrize(
    ("provider", "expected_url"),
    [
        ("openai", "https://api.openai.com/v1"),
        ("siliconflow", "https://api.siliconflow.cn/v1"),
        ("zhipu", "https://open.bigmodel.cn/api/paas/v4"),
        ("openrouter", "https://openrouter.ai/api/v1"),
    ],
)
def test_openai_compatible_providers_use_expected_base_url(
    provider: str, expected_url: str
) -> None:
    settings = _settings(embedding_provider=provider, embedding_api_key="sk-test")
    instance = create_embedding_provider(settings)
    assert isinstance(instance, OpenAICompatibleEmbeddingProvider)
    assert instance.provider == provider
    assert instance.base_url == expected_url
    assert instance.model == settings.embedding_model
    assert instance.dimensions == settings.embedding_dimensions


def test_openai_provider_falls_back_to_openai_api_key() -> None:
    settings = _settings(embedding_provider="openai", openai_api_key="sk-openai")
    provider = create_embedding_provider(settings)
    assert isinstance(provider, OpenAICompatibleEmbeddingProvider)
    assert provider._embeddings.openai_api_key.get_secret_value() == "sk-openai"


def test_qwen_uses_dashscope_native_provider() -> None:
    settings = _settings(embedding_provider="qwen", embedding_api_key="sk-dashscope")
    provider = create_embedding_provider(settings)
    assert isinstance(provider, DashScopeEmbeddingProvider)
    assert provider.provider == "qwen"
    assert provider.model == "qwen3.7-text-embedding"
    assert provider.base_url == DASHSCOPE_NATIVE_EMBEDDING_URL
    assert provider.dimensions == 1024


def test_qwen_provider_requires_api_key() -> None:
    settings = _settings(embedding_provider="qwen")
    with pytest.raises(ValueError, match="EMBEDDING_API_KEY"):
        create_embedding_provider(settings)


def test_qwen_with_explicit_base_url_uses_compatible_mode() -> None:
    settings = _settings(
        embedding_provider="qwen",
        embedding_api_key="sk-test",
        embedding_base_url="https://proxy.example.com/v1",
    )
    provider = create_embedding_provider(settings)
    assert isinstance(provider, OpenAICompatibleEmbeddingProvider)
    assert provider.base_url == "https://proxy.example.com/v1"


def test_qwen_with_host_root_base_url_uses_native_endpoint() -> None:
    settings = _settings(
        embedding_provider="qwen",
        embedding_api_key="sk-test",
        embedding_base_url="https://dashscope.aliyuncs.com",
    )
    provider = create_embedding_provider(settings)
    assert isinstance(provider, DashScopeEmbeddingProvider)
    assert provider.base_url == DASHSCOPE_NATIVE_EMBEDDING_URL


@respx.mock
async def test_qwen_embed_documents_native_request() -> None:
    settings = _settings(embedding_provider="qwen", embedding_api_key="sk-dashscope")
    provider = create_embedding_provider(settings)
    vector_a = [0.1] * 1024
    vector_b = [0.2] * 1024
    route = respx.post(DASHSCOPE_NATIVE_EMBEDDING_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "output": {
                    "embeddings": [
                        {"embedding": vector_a, "text_index": 0},
                        {"embedding": vector_b, "text_index": 1},
                    ]
                },
                "usage": {"total_tokens": 8},
            },
        )
    )
    result = await provider.embed_documents(["hello", "world"])
    assert result == [vector_a, vector_b]
    request = route.calls.last.request
    assert request.headers["Authorization"] == "Bearer sk-dashscope"
    assert json.loads(request.content) == {
        "model": "qwen3.7-text-embedding",
        "input": {"texts": ["hello", "world"]},
    }


@respx.mock
async def test_qwen_embed_query_native_request() -> None:
    settings = _settings(embedding_provider="qwen", embedding_api_key="sk-dashscope")
    provider = create_embedding_provider(settings)
    vector = [0.5] * 1024
    route = respx.post(DASHSCOPE_NATIVE_EMBEDDING_URL).mock(
        return_value=httpx.Response(
            200,
            json={"output": {"embeddings": [{"embedding": vector, "text_index": 0}]}},
        )
    )
    result = await provider.embed_query("paper question")
    assert result == vector
    request = route.calls.last.request
    assert json.loads(request.content)["input"] == {"texts": ["paper question"]}


def test_openai_compatible_provider_requires_api_key() -> None:
    settings = _settings(embedding_provider="siliconflow")
    with pytest.raises(ValueError, match="EMBEDDING_API_KEY"):
        create_embedding_provider(settings)


def test_custom_openai_requires_base_url() -> None:
    settings = _settings(embedding_provider="custom_openai", embedding_api_key="sk-test")
    with pytest.raises(ValueError, match="EMBEDDING_BASE_URL"):
        create_embedding_provider(settings)


def test_custom_openai_uses_configured_base_url() -> None:
    settings = _settings(
        embedding_provider="custom_openai",
        embedding_base_url="https://proxy.example.com/v1",
        embedding_api_key="sk-test",
    )
    provider = create_embedding_provider(settings)
    assert isinstance(provider, OpenAICompatibleEmbeddingProvider)
    assert provider.base_url == "https://proxy.example.com/v1"


def test_ollama_provider_uses_dimensions() -> None:
    settings = _settings(embedding_provider="ollama", embedding_model="qwen3-embedding:4b")
    provider = create_embedding_provider(settings)
    assert isinstance(provider, OllamaEmbeddingProvider)
    assert provider.base_url == EMBEDDING_BASE_URLS["ollama"]
    assert provider.model == "qwen3-embedding:4b"
    assert provider.dimensions == 1024
