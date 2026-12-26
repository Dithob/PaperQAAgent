import json

import respx
from httpx import Response

from app.core.config import Settings
from app.models.schemas import AgentChatRequest, LLMConfig, PaperSearchResult
from app.services.embedding import stable_embedding
from app.services.llm_providers import chat_stream
from app.services.paper_agent import PaperChatAgent
from app.services.storage import InMemoryPaperRepository, make_chunk

OPENAI_URL = "https://api.openai.com/v1/chat/completions"
EVIDENCE_TEXT = "The experiment improves retrieval precision."


def _openai_config() -> LLMConfig:
    return LLMConfig(
        provider="openai",
        model="gpt-test",
        api_key="secret",
        base_url="https://api.openai.com/v1",
    )


def _sse(*payloads: dict) -> str:
    return "".join(f"data: {json.dumps(payload)}\n\n" for payload in payloads)


def _openai_sse(*chunks: str) -> str:
    payloads = [
        {"choices": [{"delta": {"content": chunk}, "finish_reason": None}]} for chunk in chunks
    ]
    payloads.append({"choices": [{"delta": {}, "finish_reason": "stop"}]})
    body = _sse(*payloads)
    return f"{body}data: [DONE]\n\n"


async def _streaming_agent_setup():
    repository = InMemoryPaperRepository(embedding_dimensions=128)
    paper = await repository.upsert_paper_from_result(PaperSearchResult(title="Streamed QA"))
    chunk = make_chunk(paper.id, 4, "Results", None, EVIDENCE_TEXT)
    await repository.replace_pages_and_chunks(
        paper.id,
        [],
        [chunk],
        {chunk.id: stable_embedding(chunk.text, 128)},
    )
    return repository, paper, chunk


async def _run_streaming_agent(repository, paper, *, stream: bool) -> list:
    agent = PaperChatAgent(Settings(_env_file=None), repository)
    return [
        event
        async for event in agent.stream(
            AgentChatRequest(
                paper_id=paper.id,
                message="What improves precision?",
                reasoning_level="fast",
                strict_citations=True,
                llm_config=_openai_config(),
                stream=stream,
            )
        )
    ]


async def test_chat_stream_openai_compatible_collects_deltas() -> None:
    with respx.mock:
        respx.post(OPENAI_URL).mock(
            return_value=Response(
                200,
                text=_openai_sse("Precision ", "improves ", "[p.4]."),
                headers={"content-type": "text/event-stream"},
            )
        )
        deltas = [
            delta
            async for delta in chat_stream(_openai_config(), "system", "question")
        ]

    assert "".join(delta.text for delta in deltas) == "Precision improves [p.4]."
    assert deltas[-1].finish_reason == "stop"


async def test_chat_stream_anthropic_collects_deltas() -> None:
    config = LLMConfig(
        provider="anthropic",
        model="claude-test",
        api_key="secret",
        base_url="https://api.anthropic.com",
    )
    body = _sse(
        {"type": "message_start", "message": {"usage": {"input_tokens": 10}}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Hello "}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "[p.4]"}},
        {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 5}},
        {"type": "message_stop"},
    )
    with respx.mock:
        respx.post("https://api.anthropic.com/v1/messages").mock(
            return_value=Response(200, text=body, headers={"content-type": "text/event-stream"})
        )
        deltas = [delta async for delta in chat_stream(config, "system", "question")]

    assert "".join(delta.text for delta in deltas) == "Hello [p.4]"
    assert deltas[-1].finish_reason == "end_turn"
    assert deltas[-1].usage == {"output_tokens": 5}


async def test_chat_stream_gemini_collects_deltas() -> None:
    config = LLMConfig(
        provider="gemini",
        model="gemini-test",
        api_key="secret",
        base_url="https://generativelanguage.googleapis.com/v1beta",
    )
    body = _sse(
        {"candidates": [{"content": {"parts": [{"text": "Hello "}]}}]},
        {
            "candidates": [{"content": {"parts": [{"text": "[p.4]"}]}, "finishReason": "STOP"}],
            "usageMetadata": {"totalTokenCount": 7},
        },
    )
    with respx.mock:
        respx.post(
            "https://generativelanguage.googleapis.com/v1beta/models/gemini-test:streamGenerateContent"
        ).mock(return_value=Response(200, text=body, headers={"content-type": "text/event-stream"}))
        deltas = [delta async for delta in chat_stream(config, "system", "question")]

    assert "".join(delta.text for delta in deltas) == "Hello [p.4]"
    assert deltas[-1].finish_reason == "STOP"
    assert deltas[-1].usage == {"totalTokenCount": 7}


async def test_chat_stream_raises_before_emitting_on_http_error() -> None:
    with respx.mock:
        respx.post(OPENAI_URL).mock(return_value=Response(500, text="boom"))
        deltas = []
        try:
            async for delta in chat_stream(_openai_config(), "system", "question"):
                deltas.append(delta)
        except ValueError as exc:
            assert "500" in str(exc)
        else:  # pragma: no cover - the call must raise
            raise AssertionError("chat_stream should raise on a non-2xx response")

    assert deltas == []


@respx.mock
async def test_agent_emits_token_events_before_final() -> None:
    repository, paper, chunk = await _streaming_agent_setup()
    respx.post(OPENAI_URL).mock(
        return_value=Response(
            200,
            text=_openai_sse("Precision ", "improves ", "[p.4]."),
            headers={"content-type": "text/event-stream"},
        )
    )

    events = await _run_streaming_agent(repository, paper, stream=True)

    names = [event.event for event in events]
    assert "token" in names
    assert names[-1] == "final"
    assert names.index("token") < names.index("final")
    streamed = "".join(
        event.payload["delta"] for event in events if event.event == "token"
    )
    final = events[-1].payload
    assert streamed == "Precision improves [p.4]."
    assert final["answer"] == streamed
    assert final["corrected"] is False
    assert [citation["chunk_id"] for citation in final["citations"]] == [str(chunk.id)]


@respx.mock
async def test_agent_falls_back_to_non_streaming_when_stream_fails() -> None:
    """A provider that rejects streaming must not lose the answer."""
    repository, paper, chunk = await _streaming_agent_setup()
    respx.post(OPENAI_URL).mock(
        side_effect=[
            Response(400, text="streaming not supported"),
            Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {
                                        "summary": "Precision improves.",
                                        "claims": [
                                            {
                                                "text": "Precision improves.",
                                                "evidence_chunk_ids": [str(chunk.id)],
                                            }
                                        ],
                                        "abstained": False,
                                    }
                                )
                            },
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1},
                },
            ),
        ]
    )

    events = await _run_streaming_agent(repository, paper, stream=True)

    assert [event.event for event in events].count("token") == 0
    final = events[-1].payload
    assert final["answer"].startswith("Precision improves.")
    assert final["corrected"] is False
    assert final["usage"] == {"prompt_tokens": 1, "completion_tokens": 1}


@respx.mock
async def test_agent_revises_answer_that_fails_citation_check() -> None:
    """One revision attempt is made before degrading to an evidence summary."""
    repository, paper, chunk = await _streaming_agent_setup()
    respx.post(OPENAI_URL).mock(
        side_effect=[
            # First answer: prose without any page citation, so page-level
            # verification fails in strict mode.
            Response(
                200,
                text=_openai_sse("Precision improves a lot."),
                headers={"content-type": "text/event-stream"},
            ),
            # Revision attempt: now grounded.
            Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {"content": "Precision improves [p.4]."},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1},
                },
            ),
        ]
    )

    events = await _run_streaming_agent(repository, paper, stream=True)

    final = events[-1].payload
    assert final["corrected"] is True
    assert final["answer"] == "Precision improves [p.4]."
    assert [citation["chunk_id"] for citation in final["citations"]] == [str(chunk.id)]

    revision_steps = [step for step in repository.agent_run_steps if step.name == "citation_revision"]
    assert len(revision_steps) == 1
    assert revision_steps[0].status == "succeeded"


@respx.mock
async def test_agent_without_stream_flag_emits_no_token_events() -> None:
    repository, paper, _ = await _streaming_agent_setup()
    respx.post(OPENAI_URL).mock(
        return_value=Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "summary": "Precision improves.",
                                    "claims": [],
                                    "abstained": False,
                                }
                            )
                        },
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1},
            },
        )
    )

    events = await _run_streaming_agent(repository, paper, stream=False)

    assert [event.event for event in events].count("token") == 0
    assert events[-1].event == "final"
