import json
from uuid import uuid4

import respx
from httpx import Response

from app.core.config import Settings
from app.models.schemas import (
    AgentChatRequest,
    EvidencePacket,
    GroundedAnswer,
    LLMConfig,
    PaperSearchResult,
)
from app.services.citation_verifier import CitationVerification, CitationVerifier
from app.services.embedding import stable_embedding
from app.services.evidence_builder import EvidenceBuilder
from app.services.llm_providers import parse_grounded_answer
from app.services.paper_agent import PaperChatAgent, evidence_coverage
from app.services.storage import InMemoryPaperRepository, make_chunk


async def test_evidence_builder_preserves_page_bbox_and_scores() -> None:
    repository = InMemoryPaperRepository(embedding_dimensions=128)
    paper = await repository.upsert_paper_from_result(PaperSearchResult(title="Agent Paper"))
    chunk = make_chunk(paper.id, 3, "Methods", None, "The agent retrieves evidence before answering.")
    chunk = chunk.model_copy(update={"score": 0.42})

    packet = EvidenceBuilder().build(paper.id, "How does it answer?", [chunk])

    assert packet.paper_id == paper.id
    assert packet.items[0].chunk_id == chunk.id
    assert packet.items[0].page_number == 3
    assert packet.items[0].score == 0.42


def test_citation_verifier_requires_page_citations_in_strict_mode() -> None:
    verifier = CitationVerifier()
    packet = EvidencePacket(
        paper_id="00000000-0000-0000-0000-000000000000",
        question="What is the method?",
        items=[
            {
                "chunk_id": "00000000-0000-0000-0000-000000000001",
                "page_number": 2,
                "text": "Method evidence",
            }
        ],
    )

    missing = verifier.verify("The method retrieves passages.", packet, strict=True)
    cited = verifier.verify("The method retrieves passages [p.2].", packet, strict=True)

    assert missing.ok is False
    assert missing.missing_citations is True
    assert cited.ok is True


def test_citation_verifier_requires_claim_chunk_links() -> None:
    verifier = CitationVerifier()
    packet = EvidencePacket(
        paper_id="00000000-0000-0000-0000-000000000000",
        question="What is the method?",
        items=[
            {
                "chunk_id": "00000000-0000-0000-0000-000000000001",
                "page_number": 2,
                "text": "Method evidence",
            }
        ],
    )
    valid = GroundedAnswer(
        summary="The method retrieves evidence.",
        claims=[
            {
                "text": "The method retrieves evidence.",
                "evidence_chunk_ids": ["00000000-0000-0000-0000-000000000001"],
            }
        ],
    )
    invalid = GroundedAnswer(
        summary="The method is accurate.",
        claims=[
            {
                "text": "The method is accurate.",
                "evidence_chunk_ids": ["00000000-0000-0000-0000-000000000099"],
            }
        ],
    )

    assert verifier.verify_claims(valid, packet, strict=True).ok is True
    assert verifier.verify_claims(invalid, packet, strict=True).ok is False


def test_parse_grounded_answer_accepts_json_code_fence() -> None:
    answer = parse_grounded_answer('```json\n{"summary":"ok","claims":[],"abstained":true}\n```')

    assert answer.abstained is True
    assert answer.summary == "ok"


def test_evidence_coverage_reflects_grounded_claim_ratio() -> None:
    packet = EvidencePacket(
        paper_id="00000000-0000-0000-0000-000000000000",
        question="What is the method?",
        items=[
            {
                "chunk_id": "00000000-0000-0000-0000-000000000001",
                "page_number": 2,
                "text": "Method evidence",
            }
        ],
    )
    partial = GroundedAnswer(
        summary="Mixed.",
        claims=[
            {"text": "Grounded.", "evidence_chunk_ids": ["00000000-0000-0000-0000-000000000001"]},
            {"text": "Ungrounded.", "evidence_chunk_ids": ["00000000-0000-0000-0000-000000000099"]},
        ],
    )
    verified = CitationVerification(
        ok=True, cited_pages=[2], missing_citations=False, detail="ok"
    )
    unverified = CitationVerification(
        ok=False, cited_pages=[], missing_citations=True, detail="nope"
    )
    empty_packet = EvidencePacket(
        paper_id="00000000-0000-0000-0000-000000000000", question="?", items=[]
    )

    assert evidence_coverage(packet, partial, verified) == 0.5
    assert evidence_coverage(packet, GroundedAnswer(summary="none", abstained=True), verified) == 0.0
    assert evidence_coverage(packet, None, verified) == 1.0
    assert evidence_coverage(packet, None, unverified) == 0.0
    assert evidence_coverage(empty_packet, None, verified) == 0.0


async def test_agent_stream_emits_steps_and_final_for_ready_paper() -> None:
    repository = InMemoryPaperRepository(embedding_dimensions=128)
    paper = await repository.upsert_paper_from_result(PaperSearchResult(title="Grounded QA"))
    chunk = make_chunk(
        paper.id,
        1,
        "Method",
        None,
        "The system retrieves paper passages and answers only from evidence.",
    )
    await repository.replace_pages_and_chunks(
        paper.id,
        [],
        [chunk],
        {chunk.id: stable_embedding(chunk.text, 128)},
    )
    agent = PaperChatAgent(Settings(_env_file=None), repository)

    events = [
        event async for event in agent.stream(
            AgentChatRequest(
                paper_id=paper.id,
                message="How does the system answer?",
                reasoning_level="fast",
                strict_citations=True,
            )
        )
    ]

    event_names = [event.event for event in events]
    assert "run_started" in event_names
    assert "tool_started" in event_names
    assert "tool_finished" in event_names
    assert event_names[-1] == "final"
    assert events[-1].payload["citations"]
    assert "[p.1]" in events[-1].payload["answer"]


@respx.mock
async def test_agent_renders_only_claim_linked_citations() -> None:
    repository = InMemoryPaperRepository(embedding_dimensions=128)
    paper = await repository.upsert_paper_from_result(PaperSearchResult(title="Structured QA"))
    chunk = make_chunk(paper.id, 4, "Results", None, "The experiment improves retrieval precision.")
    await repository.replace_pages_and_chunks(
        paper.id,
        [],
        [chunk],
        {chunk.id: stable_embedding(chunk.text, 128)},
    )
    respx.post("https://api.openai.com/v1/chat/completions").mock(
        return_value=Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": (
                                '{"summary":"The experiment improves retrieval.",'
                                f'"claims":[{{"text":"Precision improves.","evidence_chunk_ids":["{chunk.id}"]}}],'
                                '"abstained":false}'
                            )
                        },
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1},
            },
        )
    )
    agent = PaperChatAgent(Settings(_env_file=None), repository)

    events = [
        event
        async for event in agent.stream(
            AgentChatRequest(
                paper_id=paper.id,
                message="What improves precision?",
                reasoning_level="fast",
                strict_citations=True,
                llm_config=LLMConfig(
                    provider="openai",
                    model="gpt-test",
                    api_key="secret",
                    base_url="https://api.openai.com/v1",
                ),
            )
        )
    ]

    final = events[-1].payload
    assert final["citations"]
    assert len(final["citations"]) == 1
    assert final["citations"][0]["chunk_id"] == str(chunk.id)
    assert "[p.4]" in final["answer"]


def test_citation_verifier_non_strict_accepts_partially_grounded_claims() -> None:
    verifier = CitationVerifier()
    packet = EvidencePacket(
        paper_id="00000000-0000-0000-0000-000000000000",
        question="What is the method?",
        items=[
            {
                "chunk_id": "00000000-0000-0000-0000-000000000001",
                "page_number": 2,
                "text": "Method evidence",
            }
        ],
    )
    partially_grounded = GroundedAnswer(
        summary="Mixed grounding.",
        claims=[
            {
                "text": "Grounded claim.",
                "evidence_chunk_ids": ["00000000-0000-0000-0000-000000000001"],
            },
            {
                "text": "Ungrounded claim.",
                "evidence_chunk_ids": ["00000000-0000-0000-0000-000000000099"],
            },
        ],
    )
    fully_ungrounded = GroundedAnswer(
        summary="No grounding.",
        claims=[
            {
                "text": "Ungrounded claim.",
                "evidence_chunk_ids": ["00000000-0000-0000-0000-000000000099"],
            }
        ],
    )

    strict = verifier.verify_claims(partially_grounded, packet, strict=True)
    lenient = verifier.verify_claims(partially_grounded, packet, strict=False)
    nothing_grounded = verifier.verify_claims(fully_ungrounded, packet, strict=False)

    assert strict.ok is False
    assert lenient.ok is True
    assert lenient.cited_pages == [2]
    assert nothing_grounded.ok is False
    assert nothing_grounded.missing_citations is True


async def _ungrounded_agent_setup():
    repository = InMemoryPaperRepository(embedding_dimensions=128)
    paper = await repository.upsert_paper_from_result(PaperSearchResult(title="Ungrounded QA"))
    chunk = make_chunk(paper.id, 4, "Results", None, "The experiment improves retrieval precision.")
    await repository.replace_pages_and_chunks(
        paper.id,
        [],
        [chunk],
        {chunk.id: stable_embedding(chunk.text, 128)},
    )
    return repository, paper, chunk


def _mock_chat_completion(payload: dict) -> None:
    respx.post("https://api.openai.com/v1/chat/completions").mock(
        return_value=Response(
            200,
            json={
                "choices": [
                    {
                        "message": {"content": json.dumps(payload)},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1},
            },
        )
    )


def _ungrounded_payload() -> dict:
    """A valid grounded-answer JSON whose claim cites an unretrieved chunk."""
    return {
        "summary": "Precision improves.",
        "claims": [{"text": "Precision improves.", "evidence_chunk_ids": [str(uuid4())]}],
        "abstained": False,
    }


async def _run_agent(repository, paper, strict: bool) -> dict:
    agent = PaperChatAgent(Settings(_env_file=None), repository)
    events = [
        event
        async for event in agent.stream(
            AgentChatRequest(
                paper_id=paper.id,
                message="What improves precision?",
                reasoning_level="fast",
                strict_citations=strict,
                llm_config=LLMConfig(
                    provider="openai",
                    model="gpt-test",
                    api_key="secret",
                    base_url="https://api.openai.com/v1",
                ),
            )
        )
    ]
    assert events[-1].event == "final"
    return events[-1].payload


@respx.mock
async def test_agent_never_returns_raw_json_when_not_strict() -> None:
    repository, paper, _ = await _ungrounded_agent_setup()
    _mock_chat_completion(_ungrounded_payload())

    final = await _run_agent(repository, paper, strict=False)

    assert "claims" not in final["answer"]
    assert "{" not in final["answer"]
    assert final["answer"].startswith("Precision improves.")
    assert final["citations"] == []
    assert final["abstained"] is False


@respx.mock
async def test_agent_strict_mode_replaces_ungrounded_answer_with_evidence_summary() -> None:
    repository, paper, chunk = await _ungrounded_agent_setup()
    _mock_chat_completion(_ungrounded_payload())

    final = await _run_agent(repository, paper, strict=True)

    assert "引用校验" in final["answer"]
    assert "[p.4]" in final["answer"]
    assert [citation["chunk_id"] for citation in final["citations"]] == [str(chunk.id)]
    assert final["abstained"] is False
    # The revision attempt reuses the same ungrounded mock, so it fails and the
    # evidence summary replaces the answer.
    assert final["corrected"] is True
    revision_steps = [
        step for step in repository.agent_run_steps if step.name == "citation_revision"
    ]
    assert len(revision_steps) == 1
    assert revision_steps[0].status == "failed"
