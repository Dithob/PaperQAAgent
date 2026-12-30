import asyncio
import json
from collections import Counter
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.models.schemas import AgentChatRequest, LLMConfig, PaperSearchResult
from app.services import llm_providers
from app.services.embedding import stable_embedding
from app.services.paper_agent import PaperChatAgent
from app.services.run_manager import RunManager
from app.services.storage import InMemoryPaperRepository, make_chunk


async def setup(count=2):
    repo = InMemoryPaperRepository(128)
    project = await repo.create_project("Scoped")
    ids = []
    for i in range(count):
        doc = await repo.upsert_paper_from_result(PaperSearchResult(title=f"Study {i + 1}"))
        ids.append(doc.id)
        split = "test" if i else "dev"
        chunks = [
            make_chunk(doc.id, 1, None, None, "Method: A sparse model."),
            make_chunk(
                doc.id, 2, None, None, f"Accuracy was {81 + i} percent on the {split} split."
            ),
        ]
        await repo.replace_pages_and_chunks(
            doc.id, [], chunks, {c.id: stable_embedding(c.text, 128) for c in chunks}
        )
        await repo.set_embedding_metadata(doc.id, "hash", "hash", 128, "1")
    await repo.add_project_documents(project.id, ids)
    agent = PaperChatAgent(Settings(_env_file=None, llm_api_key=None, openai_api_key=None), repo)
    req = AgentChatRequest(
        project_id=project.id,
        scope={"mode": "project_documents"},
        message="对比各篇论文的方法和实验结果",
    )
    return repo, agent, ids, req


async def wait_for(job, name):
    async with asyncio.timeout(4):
        async for evt in job.listen():
            if evt.event == "tool_finished" and evt.payload["name"] == name:
                return evt.sequence
    raise AssertionError(job.log)


async def test_disconnect_shutdown_and_recover_parallel_branch(monkeypatch):
    repo, agent, ids, req = await setup()
    manager = RunManager()
    calls = Counter()
    gate = asyncio.Event()
    search = repo.search_chunks

    async def delayed(key, *args, **kwargs):
        calls[key] += 1
        if key == ids[1]:
            await gate.wait()
        return await search(key, *args, **kwargs)

    monkeypatch.setattr(repo, "search_chunks", delayed)
    job = manager.start(agent, req)
    stream = job.listen()
    first = await anext(stream)
    await stream.aclose()
    seq = await wait_for(job, "analyze_document:D1")
    assert not job.done
    await manager.shutdown()
    record = await repo.checkpoints.get(first.run_id)
    assert record.status == "running" and record.completed == ["analyze_document:D1"]
    assert record.pending[0] == "analyze_document:D2"
    assert record.snapshot["output"]["findings"][str(ids[0])]
    assert record.snapshot["budget"] <= 300
    gate.set()
    manager = RunManager()
    await manager.recover(PaperChatAgent(agent.workflow.settings, repo))
    await manager.recover(agent)
    events = [e async for e in manager.subscribe(agent, record, seq)]
    assert events[-1].event == "final", events
    assert any(e.event == "run_resumed" for e in events)
    assert calls[ids[0]] == 1 and calls[ids[1]] == 2
    assert len(await repo.list_qa_messages(record.session_id)) == 2
    assert len({s.name for s in repo.agent_run_steps}) == len(repo.agent_run_steps)
    assert {c["document_id"] for c in events[-1].payload["citations"]} == set(map(str, ids))
    final = await repo.checkpoints.get(first.run_id)
    assert not final.snapshot and final.status == "succeeded"
    assert [e.sequence for e in final.events] == list(range(1, len(final.events) + 1))


async def test_resume_verification_reuses_completed_synthesis(monkeypatch):
    repo, agent, ids, req = await setup()
    manager = RunManager()

    async def blocked(state):
        await asyncio.Event().wait()
        yield

    monkeypatch.setattr(agent.multi, "verify", blocked)

    job = manager.start(agent, req)
    await wait_for(job, "compare_documents")
    rec = await repo.checkpoints.latest(job.journal.record.session_id)
    paused = await manager.control(agent, rec, "pause")
    assert paused.status == "paused"
    assert "compare_documents" in paused.completed
    assert not await repo.checkpoints.running()
    fresh = PaperChatAgent(agent.workflow.settings, repo)

    async def forbidden(*args, **kwargs):
        raise AssertionError("Repeated completed step")

    monkeypatch.setattr(fresh.multi, "synthesize", forbidden)
    monkeypatch.setattr(repo, "search_chunks", forbidden)
    await manager.control(fresh, paused, "resume")
    log = [e async for e in manager.subscribe(fresh, paused, 0)]
    assert log[-1].event == "final", log
    assert not any(e.event == "paused" for e in log)
    assert (
        len(
            [
                e
                for e in log
                if e.event == "tool_started" and e.payload["name"] == "compare_documents"
            ]
        )
        == 1
    )
    assert len(await repo.list_qa_messages(rec.session_id)) == 2


async def test_restart_does_not_persist_credentials_or_repeat_generation(monkeypatch):
    repo, agent, ids, _ = await setup(1)
    req = AgentChatRequest(
        paper_id=ids[0],
        message="accuracy?",
        llm_config=LLMConfig(api_key="sk-must-never-be-persisted", model="local-test"),
    )
    from app.agent import single_document

    async def fake(*args):
        return llm_providers.LLMResult("Accuracy 81 percent [p.2]", "mock", "mock")

    async def blocked(state):
        await asyncio.Event().wait()
        yield

    monkeypatch.setattr(single_document, "answer_with_evidence", fake)
    monkeypatch.setattr(agent.workflow, "verify", blocked)
    manager = RunManager()
    job = manager.start(agent, req)
    await wait_for(job, "answer_with_citations")
    await manager.shutdown()
    record = await repo.checkpoints.get(job.journal.record.run_id)
    assert req.llm_config.api_key not in record.model_dump_json()
    assert "llm_config" not in record.snapshot["request"]
    fresh = PaperChatAgent(agent.workflow.settings, repo)
    monkeypatch.setattr(fresh.workflow, "generate", blocked)
    manager = RunManager()
    await manager.recover(fresh)
    async with asyncio.timeout(3):
        events = [e async for e in manager.subscribe(fresh, record, 0)]
    assert events[-1].event == "final" and "81 percent" in events[-1].payload["answer"]
    assert any(e.event == "run_resumed" and e.payload["local_only"] for e in events)


@pytest.mark.parametrize("action", ["cancel", "version", "document"])
async def test_cancel_or_reject_stale_checkpoint(monkeypatch, action):
    repo, agent, ids, req = await setup()
    manager = RunManager()

    async def blocked(state):
        await asyncio.Event().wait()
        yield

    monkeypatch.setattr(agent.multi, "synthesize", blocked)
    job = manager.start(agent, req)
    await wait_for(job, "check_comparability")
    record = await repo.checkpoints.get(job.journal.record.run_id)
    paused = await manager.control(agent, record, "pause")
    assert paused.status == "paused"
    if action == "cancel":
        latest = await manager.control(agent, paused, "cancel")
        assert latest.status == "cancelled" and not latest.snapshot
    else:
        if action == "version":
            paused.version = 999
            await repo.checkpoints.save(paused)
        else:
            await repo.set_parse_status(ids[1], "failed")
        await manager.control(agent, paused, "resume")
        events = [e async for e in manager.subscribe(agent, paused, 0)]
        assert events[-1].event == "error", events
        assert events[-1].payload["code"] == "incompatible_checkpoint"
    assert not await repo.checkpoints.running()
    assert len(await repo.list_qa_messages(record.session_id)) == 1


def test_http_cursor_and_scope(monkeypatch):
    from fastapi.testclient import TestClient

    from app.api.deps import repository_dep
    from app.main import app

    repo = InMemoryPaperRepository(128)
    monkeypatch.setitem(app.dependency_overrides, repository_dep, lambda: repo)
    with TestClient(app) as client:
        paper = client.post(
            "/api/papers/upload",
            files={"file": ("a.txt", b"Model accuracy 87 percent.", "text/plain")},
        ).json()["paper"]["id"]
        response = client.post(
            "/api/agent/chat/stream", json={"paper_id": paper, "message": "What is accuracy?"}
        )

        def parse(response):
            return [
                json.loads(line[6:])
                for line in response.text.splitlines()
                if line.startswith("data: ")
            ]

        final = parse(response)[-1]
        assert final["event"] == "final", response.text
        params = {"paper_id": paper, "session_id": final["session_id"]}
        path = "/api/agent/runs/" + final["run_id"]
        summary = client.get("/api/agent/runs/latest", params=params).json()
        assert (
            summary["status"] == "succeeded"
            and summary["answer_message_id"] == final["payload"]["message_id"]
        )
        result = client.get(
            path + "/events", params=params, headers={"Last-Event-ID": str(final["sequence"] - 1)}
        )
        assert parse(result) == [final]
        for wrong in ({"paper_id": str(uuid4())}, {"session_id": str(uuid4())}):
            assert client.get(path + "/events", params={**params, **wrong}).status_code == 404
            assert client.post(path + "/cancel", params={**params, **wrong}).status_code == 404


async def test_restart_between_supplementary_searches(monkeypatch):
    repo, agent, ids, req = await setup()
    req.message = "对比各篇论文的实验结果和数据集，以及训练成本"
    manager = RunManager()
    calls = Counter()
    original = agent.planner.registry._read

    async def delayed(state, key, provider, tool, call, retry):
        calls[key, retry] += 1
        if key == ids[1] and retry:
            await asyncio.Event().wait()
        return await original(state, key, provider, tool, call, retry)

    monkeypatch.setattr(agent.planner.registry, "_read", delayed)
    job = manager.start(agent, req)
    await wait_for(job, "supplement_search:D1")
    await manager.shutdown()
    record = await repo.checkpoints.get(job.journal.record.run_id)
    assert "supplement_search:D2" in record.pending
    new_agent = PaperChatAgent(agent.workflow.settings, repo)
    new_manager = RunManager()
    await new_manager.recover(new_agent)
    events = [e async for e in new_manager.subscribe(new_agent, record, 0)]
    assert events[-1].event == "final"
    assert calls[ids[0], True] == 1
    names = [e.payload["name"] for e in events if e.event == "tool_finished"]
    assert names.count("supplement_search:D1") == names.count("supplement_search:D2") == 1
    assert len(names) == len(set(names))


async def test_restart_after_answer_insert_before_final_event(monkeypatch):
    repo, agent, _, req = await setup()
    manager = RunManager()
    original = repo.add_qa_message
    inserted = asyncio.Event()

    async def write_then_crash(paper_id, role, *args, **kwargs):
        result = await original(paper_id, role, *args, **kwargs)
        if role == "assistant":
            inserted.set()
            raise asyncio.CancelledError
        return result

    monkeypatch.setattr(repo, "add_qa_message", write_then_crash)
    job = manager.start(agent, req)
    await asyncio.wait_for(inserted.wait(), 3)
    await job.task
    record = await repo.checkpoints.get(job.journal.record.run_id)
    assert record.status == "running" and record.snapshot["output"]["response"]
    before = await repo.list_qa_messages(record.session_id)
    monkeypatch.setattr(repo, "add_qa_message", original)
    manager = RunManager()
    await manager.recover(agent)
    events = [e async for e in manager.subscribe(agent, record, len(record.events))]
    assert events[-1].event == "final"
    assert all(e.event != "tool_started" for e in events)
    assert events[-1].payload["message_id"] == str(before[-1].id)
    assert len(await repo.list_qa_messages(record.session_id)) == 2
