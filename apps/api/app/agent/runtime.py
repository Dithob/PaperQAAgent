from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator, Callable
from contextlib import aclosing
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from app.agent.context import ConversationContext
from app.models.schemas import (
    AgentChatEvent,
    AgentChatRequest,
    AgentEventType,
    AgentSession,
    AskPaperResponse,
    Citation,
    EvidencePacket,
    LLMConfig,
    PaperDetail,
    ProjectDocument,
    TextChunk,
)
from app.services.retrieval import RetrievalPlan
from app.services.storage import PaperRepository


@dataclass
class Draft:
    content: str
    provider: str
    model: str
    usage: dict[str, Any] | None
    finish_reason: str | None
    history: str
    config: LLMConfig | None = field(repr=False)


@dataclass
class AgentState:
    run_id: UUID
    request: AgentChatRequest = field(repr=False)
    paper: PaperDetail | None
    session: AgentSession
    context: ConversationContext
    memory_context: str = field(default="", repr=False)
    memory_hint: str = field(default="", repr=False)
    documents: list[ProjectDocument] = field(default_factory=list)
    targets: list[UUID] = field(default_factory=list)
    findings: dict[UUID, list[Citation]] = field(default_factory=dict)
    unavailable: set[UUID] = field(default_factory=set)
    search_plan: RetrievalPlan | None = None
    dimensions: list[str] = field(default_factory=list)
    metric_groups: list[tuple[str, list[Citation]]] = field(default_factory=list)
    comparison_draft: AskPaperResponse | None = None
    mixed_splits: bool = False
    research_questions: list[tuple[str, list[UUID]]] = field(default_factory=list)
    chunks: list[TextChunk] = field(default_factory=list)
    packet: EvidencePacket | None = None
    draft: Draft | None = None
    revised_answer: str | None = None
    response: AskPaperResponse | None = None
    completed: list[str] = field(default_factory=list)
    proposal: dict | None = None
    plan_source: str = "local"
    supplements: dict[str, list[str]] = field(default_factory=dict)
    local_only: bool = False
    remaining_seconds: float | None = None
    managed: bool = False

    def event(self, kind: AgentEventType, **payload: Any) -> AgentChatEvent:
        return AgentChatEvent(
            event=kind, run_id=self.run_id, session_id=self.session.id, payload=payload
        )


@dataclass(frozen=True)
class StepResult:
    detail: str
    payload: dict[str, Any] = field(default_factory=dict)
    ok: bool = True
    insert_after: tuple[Node, ...] = ()


@dataclass(frozen=True)
class Node:
    name: str
    detail: str
    execute: Callable[[AgentState], AsyncIterator[AgentChatEvent | StepResult]]
    # Only independent per-document reads may run in a parallel stage.
    branch: dict[str, Any] | None = None
    dimensions: tuple[str, ...] = ()


MAX_CALLS = 20
MAX_PARALLEL = 4
MAX_RETRIES = 2
TASK_SECONDS = 30


@dataclass(frozen=True)
class ExecutionPlan:
    nodes: tuple[Node, ...]
    intent: str
    source: str = "local"

    def describe(self, state: AgentState) -> dict:
        names = [n.name for n in self.nodes]
        if not names or len(names) > MAX_CALLS or len(set(names)) != len(names):
            raise ValueError("Invalid agent plan")
        tasks = []
        previous = []
        parallel = []
        for node in self.nodes:
            if not node.branch and parallel:
                previous, parallel = parallel, []
            tasks.append(
                {
                    "id": node.name,
                    "tool": node.name.split(":")[0],
                    "depends_on": previous,
                    "dimensions": list(node.dimensions),
                    **(node.branch or {}),
                }
            )
            if node.branch:
                parallel.append(node.name)
            else:
                previous = [node.name]
        return dict(
            intent=self.intent,
            source=self.source,
            steps=names,
            tasks=tasks,
            dimensions=state.dimensions,
            goal=state.request.message[:180],
        )


class AgentEngine:
    """Compile trusted stages to a dependency graph. Only evidence checks may add searches."""

    def __init__(self, repository: PaperRepository):
        self.repository = repository

    async def _execute(self, state: AgentState, node: Node, deadline: float):
        started = time.perf_counter()
        if node.branch:
            yield state.event("task_started", name=node.name, **node.branch)
        yield state.event("tool_started", name=node.name, detail=node.detail)
        if node.name in ("verify_citations", "citation_verifier"):
            yield state.event("verification_started", name=node.name)
        result = None
        loop = asyncio.get_running_loop()
        limit = min(deadline, loop.time() + TASK_SECONDS)
        # Do not keep a timeout scope open while the caller is sending an SSE frame.
        async with aclosing(node.execute(state)) as stream:
            while True:
                try:
                    async with asyncio.timeout_at(limit):
                        update = await anext(stream)
                except StopAsyncIteration:
                    break
                if result is not None:
                    raise ValueError("Unexpected update after node result")
                if isinstance(update, StepResult):
                    result = update
                else:
                    yield update
        if result is None:
            raise ValueError(f"Missing result from {node.name}")
        elapsed = int((time.perf_counter() - started) * 1000)
        if not state.managed:
            await self.repository.add_agent_run_step(
                state.run_id,
                node.name,
                "succeeded" if result.ok else "failed",
                result.detail,
                elapsed_ms=elapsed,
                payload={k: v for k, v in result.payload.items() if k != "citations"},
            )
        state.completed.append(node.name)
        yield state.event(
            "tool_finished",
            name=node.name,
            detail=result.detail,
            elapsed_ms=elapsed,
            ok=result.ok,
            **result.payload,
        )
        if node.branch:
            yield state.event(
                "task_completed",
                name=node.name,
                **node.branch,
                count=result.payload.get("count", 0),
                ok=result.ok,
            )
        yield result

    async def _parallel(self, state: AgentState, nodes: tuple[Node, ...], deadline: float):
        queue = asyncio.Queue()
        semaphore = asyncio.Semaphore(MAX_PARALLEL)

        async def work(node):
            try:
                async with semaphore, aclosing(self._execute(state, node, deadline)) as stream:
                    async for event in stream:
                        if not isinstance(event, StepResult):
                            queue.put_nowait(event)
            except Exception as exc:
                queue.put_nowait(exc)
            finally:
                queue.put_nowait(None)

        tasks = [asyncio.create_task(work(node)) for node in nodes]
        remaining = len(tasks)
        try:
            while remaining:
                event = await queue.get()
                if event is None:
                    remaining -= 1
                elif isinstance(event, Exception):
                    raise event
                else:
                    yield event
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def run(
        self, state: AgentState, plan: ExecutionPlan | tuple[Node, ...]
    ) -> AsyncIterator[AgentChatEvent]:
        if not isinstance(plan, ExecutionPlan):
            plan = ExecutionPlan(plan, state.context.intent)
        yield state.event("plan_created", **plan.describe(state))
        deadline = asyncio.get_running_loop().time() + (
            state.remaining_seconds
            if state.remaining_seconds is not None
            else (300 if state.documents else 90)
        )
        i = 0
        while i < len(plan.nodes) and state.response is None:
            node = plan.nodes[i]
            if node.name in state.completed:
                i += 1
                continue
            if asyncio.get_running_loop().time() >= deadline:
                raise TimeoutError("Execution budget exhausted")
            if node.branch:
                start = i
                while i < len(plan.nodes) and plan.nodes[i].branch:
                    i += 1
                async with aclosing(
                    self._parallel(
                        state,
                        tuple(n for n in plan.nodes[start:i] if n.name not in state.completed),
                        deadline,
                    )
                ) as events:
                    async for event in events:
                        yield event
                continue
            i += 1
            async with aclosing(self._execute(state, node, deadline)) as events:
                async for event in events:
                    if not isinstance(event, StepResult):
                        yield event
                    elif event.insert_after:
                        if node.name != "check_evidence" or len(event.insert_after) > MAX_RETRIES:
                            raise ValueError("Invalid tool expansion")
                        plan = ExecutionPlan(
                            plan.nodes[:i] + event.insert_after + plan.nodes[i:],
                            plan.intent,
                            plan.source,
                        )
                        yield state.event("plan_updated", **plan.describe(state))
        if state.response is None:
            raise RuntimeError("Workflow ended without an answer")
