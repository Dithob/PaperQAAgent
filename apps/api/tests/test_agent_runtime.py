from uuid import uuid4

import pytest

from app.agent.context import build_context
from app.agent.runtime import Node, StepResult
from app.core.config import Settings
from app.models.schemas import AgentChatRequest, PaperSearchResult
from app.services.embedding import stable_embedding
from app.services.paper_agent import PaperChatAgent
from app.services.storage import InMemoryPaperRepository, make_chunk


@pytest.fixture
async def workspace():
    repo = InMemoryPaperRepository(embedding_dimensions=128)
    paper = await repo.upsert_paper_from_result(PaperSearchResult(title="Methods"))
    chunks = [
        make_chunk(paper.id, i, None, None, text)
        for i, text in enumerate(["Multiscale pooling", "Dynamic gating uses sigmoid weights"], 1)
    ]
    await repo.replace_pages_and_chunks(
        paper.id, [], chunks, {c.id: stable_embedding(c.text, 128) for c in chunks}
    )
    await repo.set_embedding_metadata(paper.id, "hash", "hash", 128, "1")
    session = await repo.create_qa_session(paper.id)
    settings = Settings(_env_file=None, llm_api_key=None, openai_api_key=None)
    request = AgentChatRequest(
        paper_id=paper.id,
        session_id=session.id,
        message="第二个具体怎么实现？",
        reasoning_level="fast",
    )
    return PaperChatAgent(settings, repo), repo, request


async def add_turn(repo, request, question="What are the methods?", answer=None):
    await repo.add_qa_message(request.paper_id, "user", question, [], request.session_id)
    await repo.add_qa_message(
        request.paper_id,
        "assistant",
        answer or "1. Multiscale pooling [p.1]\n2. **Dynamic gating** [p.2]",
        [],
        request.session_id,
    )


async def test_resolve_second_and_retrieve_fresh_evidence(workspace):
    agent, repo, req = workspace
    await add_turn(repo, req)
    events = [e async for e in agent.stream(req)]
    assert [e.event for e in events[:4]] == [
        "run_started",
        "context_loaded",
        "query_rewritten",
        "plan_created",
    ]
    assert events[1].payload == {"message_count": 2}
    assert events[2].payload["focus"] == "Dynamic gating"
    assert events[3].payload["intent"] == "follow_up"
    assert events[-1].event == "final"
    assert "sigmoid weights" in events[-1].payload["answer"]
    assert [c["page_number"] for c in events[-1].payload["citations"]] == [2]
    history = await repo.list_qa_messages(req.session_id)
    assert history[-2].content == req.message
    assert [s.name for s in repo.agent_run_steps] == events[3].payload["steps"]
    assert build_context("那这个方法有什么局限？", history).focus == "Dynamic gating"


async def test_table_preserves_citations_without_model_or_retrieval(workspace, monkeypatch):
    agent, repo, req = workspace
    await add_turn(repo, req)
    previous = [e async for e in agent.stream(req)][-1].payload

    def unexpected(*args):
        raise AssertionError("History formatting must not call documents or the model")

    monkeypatch.setattr(agent.workflow.retrieval, "retrieve_plan", unexpected)
    monkeypatch.setattr(agent.workflow, "_env_llm_config", unexpected)
    req.message = "帮我把刚才讨论的内容整理成表格"
    events = [e async for e in agent.stream(req)]
    assert events[-1].event == "final"
    assert events[-1].payload["answer"].startswith("| # | 上轮回答 |")
    assert "[p.2]" in events[-1].payload["answer"]
    assert events[-1].payload["citations"] == previous["citations"]
    assert [e.payload["name"] for e in events if e.event == "tool_started"] == ["format_history"]


async def test_ambiguous_reference_does_not_guess(workspace):
    agent, repo, req = workspace
    await add_turn(repo, req, answer="1. x\n2. y\n1. a\n2. b")
    events = [e async for e in agent.stream(req)]
    assert events[-1].payload["model"] == "clarification"
    assert events[-1].payload["abstained"]
    assert not events[-1].payload["citations"]
    assert [s.name for s in repo.agent_run_steps] == ["clarify"]


async def test_history_budget_and_first_turn(workspace):
    _, repo, req = workspace
    await add_turn(repo, req, "Dynamic gating")
    for i in range(30):
        await add_turn(repo, req, f"other-{i}" * 100, "answer" * 400)
    messages = await repo.list_qa_messages(req.session_id)
    context = build_context("最早讨论的是什么？", messages)
    assert context.focus == "Dynamic gating"
    assert "other-29" in context.history and len(context.history) < 4000
    assert build_context("What is precision?", messages).query == "What is precision?"
    assert build_context("原文第二个实验是什么？", messages).intent == "document_qa"


async def test_turn_guard_cancellation_and_session_isolation(workspace):
    agent, repo, req = workspace
    await add_turn(repo, req)
    pending = agent.stream(req)
    first = await anext(pending)
    assert first.event == "run_started"
    await anext(pending)
    other = PaperChatAgent(Settings(_env_file=None, llm_api_key=None, openai_api_key=None), repo)
    conflict = [e async for e in other.stream(req)]
    assert [e.event for e in conflict] == ["error"]
    await pending.aclose()
    assert repo.agent_runs[first.run_id].status == "cancelled"
    assert [e async for e in other.stream(req)][-1].event == "final"
    foreign = await repo.create_qa_session(uuid4())
    req.session_id = foreign.id
    assert [e.event async for e in agent.stream(req)] == ["error"]
    assert not await repo.list_qa_messages(foreign.id)


async def test_workflow_node_can_be_inserted_and_no_evidence_short_circuits(workspace, monkeypatch):
    agent, repo, req = workspace
    req.message = "unfindableterm"
    plan = agent.workflow.plan

    async def inspect(state):
        assert not state.chunks
        assert state.completed == ["planner"]
        yield StepResult("observed")

    def with_inspection(state):
        nodes = plan(state)
        return (nodes[0], Node("inspection", "inspect", inspect), *nodes[1:])

    monkeypatch.setattr(agent.workflow, "plan", with_inspection)
    events = [e async for e in agent.stream(req)]
    assert events[-1].payload["abstained"]
    assert [s.name for s in repo.agent_run_steps] == [
        "planner",
        "inspection",
        "retrieve_passages",
        "evidence_builder",
    ]
    assert repo.agent_runs[events[0].run_id].status == "succeeded"


async def test_reuse_valid_anchor_but_not_stale_text(workspace, monkeypatch):
    agent, repo, req = workspace
    chunk = repo.chunks[req.paper_id][1]
    await repo.add_qa_message(req.paper_id, "user", "What methods?", [], req.session_id)
    await repo.add_qa_message(
        req.paper_id,
        "assistant",
        "1. pooling [p.1]\n2. gating [p.2]",
        [{"chunk_id": str(chunk.id), "page_number": 2, "text": "invented old content"}],
        req.session_id,
    )

    async def miss(*args):
        return []

    monkeypatch.setattr(agent.workflow.retrieval, "retrieve_plan", miss)
    events = [e async for e in agent.stream(req)]
    assert "sigmoid weights" in events[-1].payload["answer"]
    assert "invented old content" not in events[-1].payload["answer"]
    assert (
        next(s for s in repo.agent_run_steps if s.name == "retrieve_passages").payload["reused"]
        == 1
    )
    repo.chunks[req.paper_id] = []
    req.message = "那这个方法有什么局限性？"
    events = [e async for e in agent.stream(req)]
    assert events[-1].payload["abstained"]
    assert not events[-1].payload["citations"]


async def test_local_answer_does_not_attach_unshown_chunks_on_same_page(workspace, monkeypatch):
    agent, _, request = workspace
    request.message = "What are the methods?"
    chunks = [make_chunk(request.paper_id, 1, None, None, f"Methods sample {i}") for i in range(5)]

    async def retrieve(*args):
        return chunks

    monkeypatch.setattr(agent.workflow.retrieval, "retrieve_plan", retrieve)
    events = [event async for event in agent.stream(request)]
    result = events[-1].payload
    assert "Methods sample 4" not in result["answer"]
    assert [c["chunk_id"] for c in result["citations"]] == [str(c.id) for c in chunks[:4]]
