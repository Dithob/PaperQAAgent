"""Drive the same worker, journal and tools as the HTTP endpoint, without network services."""

from __future__ import annotations

import asyncio
import json
from contextlib import aclosing
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import patch

from app.agent import multi_document, planner
from app.agent.runtime import AgentEngine
from app.core.config import Settings
from app.models.schemas import AgentChatRequest, PaperSearchResult
from app.services.embedding import stable_embedding
from app.services.llm_providers import LLMResult
from app.services.paper_agent import PaperChatAgent
from app.services.pdf_service import PdfService
from app.services.run_manager import RunManager
from app.services.storage import InMemoryPaperRepository, make_chunk

from .dataset import PDF, Case, Dataset

DIM = 1024


class ProbeRepository(InMemoryPaperRepository):
    def __init__(self):
        super().__init__(DIM)
        self.labels = {}
        self.reads = []
        self.fail = None

    async def search_chunks(self, paper_id, query, limit, *, lexical_query=None):
        label = self.labels[paper_id]
        call = dict(doc=label, limit=limit, pages=[])
        self.reads.append(call)
        if label == self.fail:
            call["fault"] = True
            raise OSError("Injected retrieval failure")
        result = await super().search_chunks(paper_id, query, limit, lexical_query=lexical_query)
        call["pages"] = [c.page_number for c in result]
        return result


class ProbeEngine(AgentEngine):
    """Hold an actual node before dispatch, leaving sibling tools free to finish."""

    def __init__(self, repo, before=None):
        super().__init__(repo)
        self.before = before
        self.arrived = asyncio.Event()
        self.release = asyncio.Event()
        self.state = None

    async def _execute(self, state, node, deadline):
        self.state = state
        if node.name == self.before:
            self.arrived.set()
            await self.release.wait()
        async with aclosing(super()._execute(state, node, deadline)) as updates:
            async for update in updates:
                yield update


class SuiteRunner:
    def __init__(self):
        self.settings = Settings(
            _env_file=None,
            storage_backend="memory",
            embedding_provider="hash",
            embedding_dimensions=DIM,
            llm_provider="openai",
            llm_api_key=None,
            openai_api_key=None,
        )
        self.repo = ProbeRepository()
        self.ids = {}
        self.chunks = {}

    async def prepare(self, suite: Dataset):
        repo = self.repo
        project = await repo.create_project("Offline evaluation")
        self.project = project.id
        pages = {}
        for key, content in {"PDF": [], **suite.documents}.items():
            doc = await repo.upsert_paper_from_result(PaperSearchResult(title="Study " + key))
            self.ids[key] = doc.id
            repo.labels[doc.id] = key
            if key == "PDF":
                await PdfService(self.settings, repo).parse_and_index(doc.id, PDF)
            else:
                chunks = [
                    make_chunk(doc.id, i, None, None, text) for i, text in enumerate(content, 1)
                ]
                await repo.replace_pages_and_chunks(
                    doc.id, [], chunks, {c.id: stable_embedding(c.text, DIM) for c in chunks}
                )
                await repo.set_embedding_metadata(doc.id, "hash", "hash", DIM, "1")
            chunks = repo.chunks[doc.id]
            pages[key] = {c.page_number: c.text for c in chunks}
            if len(pages[key]) != len(chunks):
                raise ValueError("Expected exactly one fragment per page in " + key)
            self.chunks.update({str(c.id): (key, c) for c in chunks})
        await repo.add_project_documents(project.id, list(self.ids.values()))
        suite.validate_labels(pages)

    def agent(self, before=None):
        agent = PaperChatAgent(self.settings, self.repo)
        agent.engine = ProbeEngine(self.repo, before)
        return agent

    async def execute(self, case: Case):
        if not case.model_tools:
            trace = await self._execute(case)
            if case.interrupt and not case.blocked:
                # A fresh, uninterrupted control measures loss of work independently
                # of whether the reference answer itself is relevant.
                control = await self._execute(
                    case.model_copy(update={"interrupt": None, "before": None, "saved": None})
                )
                trace["recovery"]["checks"]["equivalent"] = (
                    control["status"] == "succeeded"
                    and trace["ranks"] == control["ranks"]
                    and all(
                        trace["terminal"].get(key) == control["terminal"].get(key)
                        for key in ("answer", "citations", "abstained")
                    )
                )
            return trace
        # Only replace the two model boundaries. Validation and dispatch remain real.
        tasks = [{"document": f"D{i}", "tool": tool} for i, tool in enumerate(case.model_tools, 1)]
        with (
            patch.object(
                planner, "propose_research_plan", return_value=json.dumps({"tasks": tasks})
            ) as propose,
            patch.object(
                multi_document, "chat", return_value=LLMResult("{}", "fixture", "offline")
            ) as chat,
        ):
            trace = await self._execute(case)
            trace["simulated_calls"] = propose.await_count + chat.await_count
            return trace

    async def _execute(self, case: Case):
        repo = self.repo
        repo.fail = case.fail_doc
        docs = [self.ids[key] for key in case.docs]
        scope = (
            dict(paper_id=docs[0])
            if case.single
            else dict(
                project_id=self.project, scope={"mode": "selected_documents", "document_ids": docs}
            )
        )
        request = AgentChatRequest(
            **scope,
            message=case.question,
            memory_enabled=False,
            reasoning_level="fast" if case.id.startswith("Q") else "balanced",
            stream=True,
        )
        manager = RunManager()
        agent = self.agent(case.before)
        if case.model_tools:
            agent.workflow._env_llm_config = lambda: SimpleNamespace(
                provider="fixture", model="offline"
            )
        try:
            if case.previous:
                setup = manager.start(
                    self.agent(), request.model_copy(update={"message": case.previous})
                )
                await setup.task
                if setup.log[-1].event != "final":
                    raise RuntimeError("Failed to prepare history")
                request.session_id = setup.log[-1].session_id
            repo.reads = []
            start = perf_counter()
            job = manager.start(agent, request)
            recovery = None
            if case.interrupt:
                await agent.engine.arrived.wait()
                async with aclosing(job.listen()) as stream:
                    async for event in stream:
                        if event.event == "tool_finished" and event.payload["name"] == case.saved:
                            break
                run_id = job.journal.record.run_id
                old = await repo.checkpoints.get(run_id)
                cursor = event.sequence
                if cursor is None or event.payload.get("name") != case.saved:
                    raise RuntimeError("Missing committed event")
                reads_before = len(repo.reads)
                mode = case.interrupt
                checkpoint_status = old.status
                if mode == "reconnect":
                    agent.engine.release.set()
                elif mode == "cancel":
                    await manager.control(agent, old, "cancel")
                else:
                    if mode == "pause":
                        await manager.control(agent, old, "pause")
                    else:
                        await manager.shutdown()
                    manager = RunManager()
                    agent = self.agent()
                    if mode == "stale":
                        await repo.set_parse_status(docs[0], "queued")
                        await repo.set_parse_status(docs[0], "ready")
                    record = await repo.checkpoints.get(run_id)
                    checkpoint_status = record.status
                    if mode == "pause":
                        await manager.control(agent, record, "resume")
                    else:
                        await manager.recover(agent)
                suffix = [e async for e in manager.subscribe(agent, old, cursor)]
                current = await repo.checkpoints.get(run_id)
                repeated = [
                    e.payload["name"]
                    for e in current.events[cursor:]
                    if e.event == "tool_started" and e.payload["name"] in old.completed
                ]
                steps = [s.name for s in repo.agent_run_steps if s.run_id == run_id]
                messages = await repo.list_qa_messages(old.session_id)
                expected = {"cancel": "cancelled", "stale": "failed"}.get(mode, "succeeded")
                checks = {
                    "checkpoint": checkpoint_status == ("paused" if mode == "pause" else "running"),
                    "boundary": case.saved in old.completed and case.before in old.pending,
                    "status": current.status == expected
                    and (
                        mode != "stale"
                        or current.events[-1].payload.get("code") == "incompatible_checkpoint"
                    ),
                    "cursor": [e.sequence for e in suffix]
                    == [e.sequence for e in current.events[cursor:] if e.event != "paused"],
                    "resume": sum(e.event == "run_resumed" for e in current.events)
                    == int(mode in ("restart", "pause")),
                    "messages": [m.role for m in messages]
                    == (["user"] if case.blocked else ["user", "assistant"]),
                    "reuse": not repeated
                    and len(steps) == len(set(steps))
                    and set(old.completed) <= set(steps),
                    "scope": all(
                        e.run_id == run_id and e.session_id == old.session_id
                        for e in current.events
                    ),
                }
                recovery = dict(
                    mode=mode,
                    before=case.before,
                    completed=old.completed,
                    reads_before=reads_before,
                    repeated=repeated,
                    cursor=cursor,
                    checks=checks,
                )
            else:
                await job.task
                run_id = job.journal.record.run_id
                current = await repo.checkpoints.get(run_id)
            latency = round((perf_counter() - start) * 1000, 3)
            events = current.events
            if not events:
                raise RuntimeError("No stored events")
            state = agent.engine.state
            ranks = {}
            if state:
                if case.single:
                    ranks[case.docs[0]] = [c.page_number for c in state.chunks]
                else:
                    ranks = {
                        repo.labels[key]: [c.page_number for c in hits]
                        for key, hits in state.findings.items()
                    }
            plans = [e.payload for e in events if e.event in ("plan_created", "plan_updated")]
            tools = [
                dict(
                    phase=e.event[5:],
                    name=e.payload["name"],
                    ok=e.payload.get("ok"),
                    doc=e.payload.get("document_id"),
                    ms=e.payload.get("elapsed_ms"),
                )
                for e in events
                if e.event in ("tool_started", "tool_finished")
            ]
            return dict(
                plans=plans,
                tools=tools,
                reads=repo.reads,
                ranks=ranks,
                recovery=recovery,
                ms=latency,
                status=current.status,
                terminal=events[-1].payload,
            )
        finally:
            await manager.shutdown()
