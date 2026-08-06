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
from app.services.citation_verifier import CitationVerifier
from app.services.embedding import stable_embedding
from app.services.evidence_builder import EvidenceBuilder
from app.services.llm_providers import parse_grounded_answer
from app.services.paper_agent import PaperChatAgent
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
