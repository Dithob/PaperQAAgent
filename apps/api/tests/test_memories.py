import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.agent import memory, multi_document, single_document
from app.api.deps import repository_dep
from app.api.memories import create_memory
from app.core.config import Settings
from app.main import app
from app.models.schemas import (
    AgentChatRequest,
    MemoryCreate,
    MemoryScope,
    MemoryUpdate,
    PaperSearchResult,
)
from app.services.embedding import stable_embedding
from app.services.llm_providers import LLMResult
from app.services.paper_agent import PaperChatAgent
from app.services.storage import InMemoryPaperRepository, make_chunk


@pytest.fixture
async def workspace():
    repo = InMemoryPaperRepository(128)
    project = await repo.create_project("Methods")
    ids = []
    for name in ["Alpha", "Beta", "Gamma"]:
        paper = await repo.upsert_paper_from_result(PaperSearchResult(title=name))
        ids.append(paper.id)
        chunk = make_chunk(
            paper.id, 5, None, None, f"{name} model precision {len(ids)} percent. Dataset orchard."
        )
        await repo.replace_pages_and_chunks(
            paper.id, [], [chunk], {chunk.id: stable_embedding(chunk.text, 128)}
        )
        await repo.set_embedding_metadata(paper.id, "hash", "hash", 128, "1")
    await repo.add_project_documents(project.id, ids)
    agent = PaperChatAgent(Settings(_env_file=None, llm_api_key=None, openai_api_key=None), repo)
    other = await repo.create_project("Other")
    await repo.add_project_documents(other.id, ids)
    return (
        repo,
        agent,
        MemoryScope(project_id=project.id),
        MemoryScope(project_id=other.id),
        MemoryScope(paper_id=ids[0]),
    )


async def ask(agent, scope, message, **kwargs):
    req = AgentChatRequest(
        **scope.model_dump(),
        message=message,
        scope={"mode": "project_documents"} if scope.project_id else "current_paper",
        **kwargs,
    )
    events = [e async for e in agent.stream(req)]
    assert events[-1].event == "final", events[-1].payload
    return events


async def test_confirmation_replacement_and_isolation(workspace):
    repo, agent, a, b, paper = workspace
    await memory.save(repo, MemoryCreate(category="research_direction", content="通用方向"))
    await memory.save(repo, MemoryCreate(category="technical_preference", content="PyTorch"))
    events = await ask(agent, a, "我的研究方向是多模态融合。以后分析论文时，重点关注参数量。")
    assert [e.payload["status"] for e in events if e.event == "memory_saved"] == ["candidate"] * 2
    assert "通用方向" in (await ask(agent, a, "我的研究方向是什么？"))[-1].payload["answer"]
    for m in await repo.memories.list(a):
        await memory.edit(repo, a, m.id, MemoryUpdate(status="active"))
    new = await ask(agent, a, "我的研究方向是什么？")
    assert new[0].session_id != events[0].session_id
    assert "多模态融合" in new[-1].payload["answer"] and "通用方向" not in new[-1].payload["answer"]
    for scope in (b, paper):
        assert {m.content for m in await memory.recall(repo, scope, "")} == {"通用方向", "PyTorch"}
    for _ in range(2):
        await ask(agent, a, "请记住，我的研究方向是图神经网络。")
    items = await repo.memories.list(a)
    assert len(items) == 3
    assert next(m for m in items if "多模态" in m.content).status == "superseded"
    assert "多模态" not in memory.describe(await memory.recall(repo, a, "多模态"))


async def test_topic_records_only_grounded_sources(workspace):
    repo, agent, a, b, paper = workspace
    events = await ask(agent, a, "对比三篇的模型和实验结果")
    (topic,) = await repo.memories.list(a)
    assert topic.source_session_id == events[0].session_id
    assert str(topic.source_message_id) == events[-1].payload["message_id"]
    assert len(topic.source_document_ids) == 3 and topic.evidence_ids
    assert "percent" not in topic.content
    assert "Alpha" in (await ask(agent, a, "我们之前讨论过哪些论文？"))[-1].payload["answer"]
    assert not await repo.memories.list(b)
    await ask(agent, paper, "分析 precision", memory_enabled=False)
    await ask(agent, paper, "记住我喜欢稀疏模型", memory_enabled=False)
    await ask(agent, paper, "precision?")
    assert not await repo.memories.list(paper)
    await ask(agent, paper, "分析 precision")
    assert (await repo.memories.list(paper))[0].source_document_ids == [paper.paper_id]


@pytest.mark.parametrize("project", [True, False])
async def test_prompt_uses_current_active_memories(workspace, project, monkeypatch):
    repo, agent, a, b, paper = workspace
    scope = a if project else paper
    events = await ask(agent, scope, "记住我偏好OldValue")
    await ask(agent, b, "记住我偏好OtherProject")
    session = events[0].session_id
    await ask(agent, scope, "我的技术偏好是什么？", session_id=session)
    (item,) = await repo.memories.list(scope)
    await memory.edit(repo, scope, item.id, MemoryUpdate(content="NewValue"))
    prompts = []

    async def single(config, paper, packet, history):
        prompts.append(history)
        return LLMResult("Model precision 1 percent [p.5].", "test", "mock")

    async def multi(config, system, prompt):
        prompts.append(json.dumps(json.loads(prompt), ensure_ascii=False))
        return LLMResult('{"findings":[],"comparisons":[]}', "test", "mock")

    monkeypatch.setattr(single_document, "answer_with_evidence", single)
    monkeypatch.setattr(multi_document, "chat", multi)
    monkeypatch.setattr(
        agent.workflow, "_env_llm_config", lambda: SimpleNamespace(provider="test", model="mock")
    )
    for enabled in (True, False, True):
        result = await ask(
            agent,
            scope,
            "model precision?",
            session_id=session,
            memory_enabled=enabled,
            stream=False,
        )
        if not enabled:
            assert "memory_retrieved" not in [e.event for e in result]
            await memory.edit(repo, scope, item.id, None)
    assert ["NewValue" in p for p in prompts] == [True, False, False]
    assert all("OldValue" not in p and "OtherProject" not in p for p in prompts)


async def test_credentials_and_memory_store_outage(workspace, monkeypatch):
    repo, agent, a, _, paper = workspace
    request = AgentChatRequest(
        paper_id=paper.paper_id, message="记住我的 API Key 是 sk-syntheticvalue"
    )
    assert [e.event async for e in agent.stream(request)] == ["error"]
    assert not await repo.list_qa_sessions(paper.paper_id)

    async def unavailable(*args, **kwargs):
        raise TimeoutError

    monkeypatch.setattr(repo.memories, "list", unavailable)
    monkeypatch.setattr(repo.memories, "change", unavailable)
    events = await ask(agent, a, "对比三篇的模型和实验结果")
    assert [e.payload["operation"] for e in events if e.event == "memory_unavailable"] == [
        "read",
        "write",
    ]
    assert events[-1].payload["citations"]


def test_scoped_crud_and_provenance(monkeypatch):
    repo = InMemoryPaperRepository(1024)
    monkeypatch.setitem(app.dependency_overrides, repository_dep, lambda: repo)
    with TestClient(app) as client:
        url = "/api/memories"
        a, b = [client.post("/api/projects", json={"name": n}).json()["id"] for n in ("One", "Two")]
        data = {"category": "research_history", "content": "  My   study ", "project_id": a}
        assert client.post(url, json={**data, "content": "password: fake"}).status_code == 422
        assert client.post(url, json={**data, "source_session_id": str(uuid4())}).status_code == 404
        assert (
            client.get(url, params={"project_id": a, "paper_id": str(uuid4())}).status_code == 422
        )
        created = client.post(url, json=data)
        assert created.status_code == 201 and created.json()["content"] == "My study"
        path = url + "/" + created.json()["id"]
        for params in ({}, {"project_id": b}):
            assert client.get(url, params=params).json() == []
            assert client.patch(path, params=params, json={"content": "wrong"}).status_code == 404
            assert client.delete(path, params=params).status_code == 404
        params = {"project_id": a}
        assert client.patch(path, params=params, json={"project_id": b}).status_code == 422
        assert (
            client.patch(path, params=params, json={"content": "Updated"}).json()["content"]
            == "Updated"
        )
        assert client.delete(path, params=params).status_code == 204
        assert client.get(url, params=params).json() == []


def test_extract_profile_without_intercepting_document_tasks():
    assert [
        item[0] for item in memory.disclosures("记住，我的研究方向是图学习，我偏好 PyTorch")
    ] == ["research_direction", "technical_preference"]
    assert memory.disclosures("I prefer Rust.")[0][2] == "candidate"
    assert (
        memory.disclosures("Remember my research direction is retrieval")[0][0]
        == "research_direction"
    )
    for text in [
        "请优先分析第一篇论文的实验结果",
        "我的研究方向和这篇论文有什么联系",
        "我偏好 Python，请帮我分析代码",
        "我的研究方向是机器学习，不要保存",
    ]:
        assert not memory.is_memory_turn(text)
    assert not memory.history_topic("我的研究方向是机器学习，不要保存")
    assert memory.recall_question("上次讨论过哪些问题？") == "research_history"


async def test_recall_budget_and_constrained_search(workspace):
    repo, _, scope, _, _ = workspace
    for i in range(9):
        await memory.save(
            repo,
            MemoryCreate(
                project_id=scope.project_id,
                category="research_history",
                content="模型" + str(i) + "特征" * 150,
            ),
        )
    assert not await memory.recall(repo, scope, "unrelated")
    items = await memory.recall(repo, scope, "模型")
    assert 0 < len(items) <= 6 and sum(len(m.content) for m in items) <= 1800
    assert not memory.query_hint("结合我的研究方向", items)


async def test_research_note_provenance_cannot_cross_scopes(workspace):
    repo, agent, a, b, paper = workspace
    result = (await ask(agent, a, "对比三篇的模型和实验结果"))[-1]
    data = MemoryCreate(
        project_id=a.project_id,
        category="research_history",
        content="Review model precision",
        source_session_id=result.session_id,
        source_message_id=result.payload["message_id"],
    )
    note = await create_memory(data, repo)
    assert set(map(str, note.source_document_ids)) == {
        c["document_id"] for c in result.payload["citations"]
    }
    assert set(map(str, note.evidence_ids)) == {c["chunk_id"] for c in result.payload["citations"]}
    for scope in (b, paper, MemoryScope()):
        with pytest.raises(HTTPException) as exc:
            await create_memory(data.model_copy(update=scope.model_dump()), repo)
        assert exc.value.status_code == 404
        assert not await repo.memories.list(scope)


async def test_personalized_retrieval_reuses_direction_in_new_session(workspace, monkeypatch):
    repo, agent, _, _, paper = workspace
    await ask(agent, paper, "记住我的研究方向是 orchard precision")
    original = repo.search_chunks
    queries = []

    async def capture(paper_id, query, *args, **kwargs):
        queries.append(query)
        return await original(paper_id, query, *args, **kwargs)

    monkeypatch.setattr(repo, "search_chunks", capture)
    events = await ask(agent, paper, "这篇论文对我的研究有什么帮助？")
    assert "orchard" in queries[-1]
    assert any(e.event == "memory_retrieved" for e in events)
    await ask(agent, paper, "这篇论文对我的研究有什么帮助？", memory_enabled=False)
    assert "orchard" not in queries[-1]
