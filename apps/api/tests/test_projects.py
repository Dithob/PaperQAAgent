import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.agent import multi_document
from app.api.deps import repository_dep
from app.core.config import Settings
from app.main import app
from app.models.schemas import AgentChatRequest, PaperSearchResult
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
    req = AgentChatRequest(
        project_id=project.id,
        message="对比这三篇的模型和实验结果",
        scope={"mode": "selected_documents", "document_ids": ids},
    )
    return repo, agent, req, ids


async def ask(agent, req):
    events = [e async for e in agent.stream(req)]
    assert events[-1].event == "final", events[-1].payload
    return events


async def test_order_followups_and_scope_snapshots(workspace):
    repo, agent, req, ids = workspace
    events = await ask(agent, req)
    assert len([e for e in events if e.event == "task_completed"]) == 3
    result = events[-1].payload
    assert [c["document_index"] for c in result["citations"]] == [1, 2, 3]
    assert all(
        c["page_number"] == 5 and c["document_title"] in result["answer"]
        for c in result["citations"]
    )
    assert "[D3-1]" in result["answer"]
    assert "D1 报告 1%" in result["answer"] and "D3 报告 3%" in result["answer"]
    follow = AgentChatRequest(
        project_id=req.project_id,
        session_id=events[0].session_id,
        message="第三篇为什么比第一篇好？",
    )
    events = await ask(agent, follow)
    assert repo.agent_runs[events[0].run_id].target_ids == [ids[2], ids[0]]
    assert "Beta" not in events[-1].payload["answer"]
    follow.message = "那前者的局限呢？"
    events = await ask(agent, follow)
    assert events[0].payload["target_ids"] == [str(ids[2])]
    # None of the synthetic passages mention limitations.
    assert events[-1].payload["abstained"] and not events[-1].payload["citations"]
    follow.message = "它的实验结果呢？"
    events = await ask(agent, follow)
    assert events[-1].payload["citations"][0]["document_index"] == 3
    follow.message = "第四篇是什么？"
    events = await ask(agent, follow)
    assert events[-1].payload["abstained"] and not events[0].payload["target_ids"]
    req.session_id = follow.session_id
    req.scope.document_ids = ids[::-1]
    req.message = "第一篇是什么？"
    events = await ask(agent, req)
    assert events[0].payload["target_ids"] == [str(ids[2])]
    assert (await repo.get_qa_session(req.session_id)).document_ids == ids[::-1]
    assert (await repo.list_qa_messages(req.session_id))[0].document_ids == ids


async def test_project_scope_isolation_and_delete(workspace):
    repo, agent, req, ids = workspace
    events = await ask(agent, req)
    req.session_id = events[0].session_id
    other = await repo.create_project("Other")
    await repo.add_project_documents(other.id, ids[:1])
    req.project_id = other.id
    assert [e.event async for e in agent.stream(req)] == ["error"]
    req.session_id = None
    assert [e.event async for e in agent.stream(req)] == ["error"]
    assert not await repo.list_project_sessions(other.id)
    await repo.delete_paper(ids[0])
    assert len(await repo.list_qa_messages(events[0].session_id)) == 2
    assert not await repo.list_qa_sessions(ids[1])


async def test_partial_retrieval_and_empty(workspace, monkeypatch):
    repo, agent, req, ids = workspace
    original = repo.search_chunks

    async def partial(paper_id, *args, **kwargs):
        if paper_id == ids[1]:
            raise TimeoutError
        if paper_id == ids[2]:
            return []
        return await original(paper_id, *args, **kwargs)

    monkeypatch.setattr(repo, "search_chunks", partial)
    result = (await ask(agent, req))[-1].payload
    assert "检索失败" in result["answer"] and "未找到相关证据" in result["answer"]
    assert [c["document_title"] for c in result["citations"]] == ["Alpha"]
    assert result["confidence"] == pytest.approx(1 / 3)


async def test_model_synthesis_rejects_wrong_or_unknown_sources(workspace, monkeypatch):
    _, agent, req, _ = workspace

    async def fake(config, system, prompt):
        assert len(json.loads(prompt)["documents"]) == 3
        return LLMResult(
            json.dumps(
                {
                    "findings": [
                        {"text": "D1 verified", "evidence": ["D1-1"]},
                        {"text": "D2 false", "evidence": ["D1-1"]},
                    ],
                    "comparisons": [
                        {"text": "D1 vs D3", "evidence": ["D1-1", "D3-1"]},
                        {"text": "invented", "evidence": ["Z99"]},
                    ],
                }
            ),
            "test",
            "mock",
        )

    monkeypatch.setattr(multi_document, "chat", fake)
    from types import SimpleNamespace

    monkeypatch.setattr(
        agent.workflow, "_env_llm_config", lambda: SimpleNamespace(provider="test", model="mock")
    )
    result = (await ask(agent, req))[-1].payload
    assert "D1 vs D3" in result["answer"] and "D1 verified" in result["answer"]
    assert "false" not in result["answer"] and "invented" not in result["answer"]
    assert len(result["citations"]) == 3


def test_project_http_and_citation_version(monkeypatch):
    repo = InMemoryPaperRepository(1024)
    monkeypatch.setitem(app.dependency_overrides, repository_dep, lambda: repo)
    with TestClient(app) as client:
        ids = [
            client.post(
                "/api/papers/upload",
                files={"file": (name + ".txt", (name + " dataset test.").encode(), "text/plain")},
            ).json()["paper"]["id"]
            for name in ("A", "B")
        ]
        project = client.post("/api/projects", json={"name": "Examples"}).json()["id"]
        base = f"/api/projects/{project}"
        assert len(client.get("/api/papers").json()) == 2
        assert (
            client.post(
                base + "/documents", json={"document_ids": [ids[0], str(uuid4())]}
            ).status_code
            == 404
        )
        assert client.get(base + "/documents").json() == []
        assert len(client.post(base + "/documents", json={"document_ids": ids + ids}).json()) == 2
        req = {
            "project_id": project,
            "scope": {"mode": "project_documents"},
            "message": "Compare datasets",
        }
        result = client.post("/api/agent/chat/stream", json=req)
        final = [
            json.loads(line[6:]) for line in result.text.splitlines() if line.startswith("data: ")
        ][-1]
        assert final["event"] == "final", final
        session_id = final["session_id"]
        assert client.get(base + "/sessions").json()[0]["id"] == session_id
        path = f"/sessions/{session_id}/messages"
        citations = client.get(base + path).json()[-1]["citations"]
        assert len(citations) == 2 and citations[0]["locator"]["kind"] == "text_lines"
        other = client.post("/api/projects", json={"name": "Separate"}).json()["id"]
        assert client.get("/api/projects/" + other + path).status_code == 404
        assert client.get("/api/agent" + path, params={"paper_id": ids[0]}).status_code == 404
        endpoint = base + "/documents/" + ids[1]
        assert (
            client.get(endpoint, params={"chunk_id": citations[1]["chunk_id"]}).status_code == 200
        )
        assert (
            client.get(endpoint, params={"chunk_id": citations[0]["chunk_id"]}).status_code == 410
        )
        assert (
            client.post("/api/agent/chat/stream", json={**req, "paper_id": ids[0]}).status_code
            == 422
        )


async def test_chinese_and_short_document_numbers(workspace):
    repo, agent, req, ids = workspace
    for question in ("对比D1和D3的模型", "第一和第三篇有什么区别？"):
        req.message = question
        events = await ask(agent, req)
        assert repo.agent_runs[events[0].run_id].target_ids == [ids[0], ids[2]]
