import asyncio
import json
from types import SimpleNamespace

import pytest

from app.agent import multi_document, planner
from app.core.config import Settings
from app.models.schemas import AgentChatRequest, LLMConfig, PaperSearchResult
from app.services import llm_providers
from app.services.embedding import stable_embedding
from app.services.paper_agent import PaperChatAgent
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


async def collect(agent, req):
    events = [e async for e in agent.stream(req)]
    assert events[-1].event == "final", events[-1].payload
    return events


def get(events, kind):
    return next(e.payload for e in events if e.event == kind)


async def test_plan_is_a_scoped_dag_and_compares_real_metrics():
    repo, agent, ids, req = await setup()
    events = await collect(agent, req)
    plan = get(events, "plan_created")
    assert plan["steps"] == [
        "analyze_document:D1",
        "analyze_document:D2",
        "check_evidence",
        "check_comparability",
        "compare_documents",
        "verify_citations",
    ]
    assert plan["tasks"][2]["depends_on"] == plan["steps"][:2]
    assert plan["dimensions"] == ["方法", "实验结果"]
    assert get(events, "evidence_collected")["count"] == 4
    assert any(e.payload.get("groups") == 1 and e.payload["mixed_splits"] for e in events)
    assert get(events, "verification_started")["name"] == "verify_citations"
    assert [s.name for s in repo.agent_run_steps][-1] == "verify_citations"
    assert "D1 报告 81%" in events[-1].payload["answer"]
    req.message = "比较第二篇的方法"
    events = await collect(agent, req)
    plan = get(events, "plan_created")
    assert plan["steps"][0] == "extract_method:D2" and "check_comparability" not in plan["steps"]
    assert {c["document_id"] for c in events[-1].payload["citations"]} == {str(ids[1])}


async def test_missing_facets_trigger_targeted_search_with_budget(monkeypatch):
    repo, agent, ids, req = await setup(12)
    calls = []

    async def sparse(doc, query, *args, **kwargs):
        calls.append((doc, query))
        return [repo.chunks[doc][0 if "方法" in query else 1]]

    monkeypatch.setattr(repo, "search_chunks", sparse)
    events = await collect(agent, req)
    plan = get(events, "plan_updated")
    assert len(calls) == 14 and len(plan["tasks"]) <= 20
    assert all("方法" not in q and "实验" in q for _, q in calls[-2:])
    assert (
        len(
            [
                e
                for e in events
                if e.event == "tool_started" and e.payload["name"].startswith("supplement_search")
            ]
        )
        == 2
    )
    assert "D1 报告 81%" in events[-1].payload["answer"]
    assert len({c["evidence_id"] for c in events[-1].payload["citations"]}) == 14
    req.reasoning_level = "fast"
    events = await collect(agent, req)
    assert not any(e.event == "plan_updated" for e in events)


async def test_single_summary_and_supplemented_evidence(monkeypatch):
    repo, agent, ids, _ = await setup(1)

    async def search(doc, query, *args, **kwargs):
        return [repo.chunks[doc][0 if "方法" in query else 1]]

    monkeypatch.setattr(repo, "search_chunks", search)
    events = await collect(agent, AgentChatRequest(paper_id=ids[0], message="总结这篇论文"))
    assert get(events, "plan_created")["intent"] == "document_summary"
    assert get(events, "plan_updated")["steps"][0] == "summarize_document:D1"
    assert "[p.2]" in events[-1].payload["answer"]
    assert "未检索到" in events[-1].payload["answer"]


@pytest.mark.parametrize(
    "bad",
    [
        "not json",
        {"tool": "run_shell"},
        {"document": "D3"},
        {"depends_on": ["D1"]},
        {"keywords": "foreign term"},
        {"dimensions": ["foreign"]},
        {"path": "secret"},
    ],
)
async def test_invalid_model_calls_never_execute(monkeypatch, bad):
    repo, agent, ids, req = await setup(1)

    async def propose(*args):
        if isinstance(bad, str):
            return bad
        return json.dumps({"tasks": [{"document": "D1", "tool": "search_document", **bad}]})

    async def synthesize(*args):
        return llm_providers.LLMResult("{}", "mock", "mock")

    monkeypatch.setattr(planner, "propose_research_plan", propose)
    monkeypatch.setattr(multi_document, "chat", synthesize)
    monkeypatch.setattr(
        agent.workflow, "_env_llm_config", lambda: SimpleNamespace(provider="mock", model="mock")
    )
    events = await collect(agent, req)
    assert get(events, "plan_created")["source"] == "fallback"
    assert get(events, "task_started")["name"] == "analyze_document:D1"
    assert events[-1].payload["citations"]


async def test_native_model_plan_controls_tools_without_exposing_config(monkeypatch):
    repo, agent, ids, req = await setup()
    req.llm_config = LLMConfig(provider="openai", api_key="fake-only-local", model="mock")

    async def post(url, headers, payload):
        assert "fake-only-local" not in str(payload)
        if "tools" in payload:
            assert payload["tool_choice"]["function"]["name"] == "plan_research"
            tasks = [
                {"document": "D2", "tool": "extract_method"},
                {"document": "D1", "tool": "extract_experiment"},
            ]
            return {
                "choices": [
                    {
                        "message": {
                            "tool_calls": [
                                {
                                    "function": {
                                        "name": "plan_research",
                                        "arguments": json.dumps({"tasks": tasks}),
                                    }
                                }
                            ]
                        }
                    }
                ]
            }
        return {"choices": [{"message": {"content": "{}"}}]}

    monkeypatch.setattr(llm_providers, "_post_json", post)
    monkeypatch.setattr(llm_providers, "_base_url", lambda config: "https://mock.invalid/v1")
    events = await collect(agent, req)
    plan = get(events, "plan_created")
    assert plan["source"] == "model"
    assert plan["steps"][:2] == ["extract_method:D2", "extract_experiment:D1"]
    assert "fake-only-local" not in str(events) + str(repo.agent_run_steps)


async def test_parallel_reads_cancel_cleanly(monkeypatch):
    repo, agent, ids, req = await setup(8)
    running = set()

    async def blocked(doc, *args, **kwargs):
        running.add(doc)
        try:
            await asyncio.Event().wait()
        finally:
            running.remove(doc)

    monkeypatch.setattr(repo, "search_chunks", blocked)
    stream = agent.stream(req)
    async with asyncio.timeout(3):
        started = 0
        async for event in stream:
            if event.event == "task_started":
                started += 1
            if started == 4:
                break
        assert len(running) == 4
        await stream.aclose()
    assert not running
    assert repo.agent_runs[event.run_id].status == "cancelled"
    assert not any(m.role == "assistant" for m in await repo.list_qa_messages(event.session_id))


async def test_missing_dimension_does_not_cite_unrelated_samples(monkeypatch):
    repo, agent, ids, req = await setup()

    async def candidates(doc, *args, **kwargs):
        return [make_chunk(doc, 1, None, None, "Dataset: 2400 samples.")]

    monkeypatch.setattr(repo, "search_chunks", candidates)
    req.message = "对比各篇论文的参数量"
    result = (await collect(agent, req))[-1].payload
    assert result["abstained"] and not result["citations"]
    assert result["answer"].count("参数量 · 未检索到") == len(ids)
    assert "2400" not in result["answer"]
    req.message = "对比各篇论文的数据集和参数量"
    result = (await collect(agent, req))[-1].payload
    assert len(result["citations"]) == len(ids) and "2400" in result["answer"]
    assert result["answer"].count("参数量 · 未检索到") == len(ids)


async def test_open_comparison_prefers_topic_over_generic_cues(monkeypatch):
    repo, agent, ids, req = await setup()

    async def candidates(doc, *args, **kwargs):
        return [
            make_chunk(doc, 1, None, None, "Conclusion: pruning reduces robustness."),
            make_chunk(doc, 2, None, None, "Abstract: sparse routing with residual adapters."),
        ]

    monkeypatch.setattr(repo, "search_chunks", candidates)
    req.message = "对比 sparse routing 和 residual adapters"
    result = (await collect(agent, req))[-1].payload
    assert [c["page_number"] for c in result["citations"]] == [2] * len(ids)
    req.message = "对比这两篇论文"
    result = (await collect(agent, req))[-1].payload
    assert {c["page_number"] for c in result["citations"]} == {1, 2}


async def test_research_questions_anchored_to_limitations_only():
    repo, agent, ids, req = await setup()
    for doc in ids:
        repo.chunks[doc][0].text = "Limitations: only one dataset was evaluated."
    req.message = "对比两篇论文的局限并给出后续研究方向"
    events = await collect(agent, req)
    assert "identify_research_gaps" in get(events, "plan_created")["steps"]
    answer = events[-1].payload["answer"]
    assert "后续研究问题（待验证）" in answer
    assert "[D1-1]" in answer.split("待验证")[-1] and "[D2-1]" in answer.split("待验证")[-1]
    single = await collect(agent, AgentChatRequest(paper_id=ids[0], message="提出后续研究方向"))
    assert "独立数据集" in single[-1].payload["answer"]
    assert "[p.1]" in single[-1].payload["answer"].split("待验证")[-1]
