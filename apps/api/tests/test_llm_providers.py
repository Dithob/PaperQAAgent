import respx
from httpx import Response

from app.models.schemas import LLMConfig
from app.services.llm_providers import chat, default_model_for_provider, provider_templates


def test_provider_templates_cover_planned_providers() -> None:
    providers = {template.id for template in provider_templates()}
    assert {
        "openai",
        "azure_openai",
        "anthropic",
        "gemini",
        "deepseek",
        "qwen",
        "moonshot",
        "zhipu",
        "doubao",
        "hunyuan",
        "minimax",
        "siliconflow",
        "stepfun",
        "xai",
        "mistral",
        "openrouter",
        "ollama",
        "custom_openai",
    }.issubset(providers)


def test_default_model_for_provider() -> None:
    assert default_model_for_provider("deepseek") == "deepseek-v4-flash"
    assert default_model_for_provider("qwen") == "qwen3.7-plus"
    assert default_model_for_provider("doubao") == "doubao-seed-2-1-pro"
    assert default_model_for_provider("hunyuan") == "hunyuan-turbos-latest"
    assert default_model_for_provider("minimax") == "MiniMax-M3"
    assert default_model_for_provider("stepfun") == "step-3.7-flash"
    assert default_model_for_provider("zhipu") == "glm-5.2"
    assert default_model_for_provider("not-a-provider") is None


@respx.mock
async def test_openai_compatible_payload_shape() -> None:
    route = respx.post("https://api.openai.com/v1/chat/completions").mock(
        return_value=Response(
            200,
            json={
                "choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1},
            },
        )
    )
    config = LLMConfig(
        provider="openai",
        model="gpt-test",
        api_key="secret",
        base_url="https://api.openai.com/v1",
    )

    result = await chat(config, "System", "User")

    assert result.content == "OK"
    assert route.called
    payload = route.calls[0].request.content.decode("utf-8")
    assert "gpt-test" in payload
    assert "System" in payload
    assert "User" in payload
    assert "secret" not in payload
