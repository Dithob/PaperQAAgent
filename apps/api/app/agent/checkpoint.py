"""Explicit, versioned resume format. Reconstruct tools from trusted code only."""

from __future__ import annotations

import time
from uuid import UUID, uuid4

from pydantic import BaseModel, Field

from app.agent.runtime import AgentState, Draft
from app.models.schemas import (
    AgentChatEvent,
    AgentChatRequest,
    AskPaperResponse,
    Citation,
    TextChunk,
)
from app.services.checkpoints import Checkpoints, RunRecord
from app.services.retrieval import RetrievalPlan

VERSION = 1
TERMINALS = {"paused": "paused", "cancelled": "cancelled", "error": "failed", "final": "succeeded"}


class Outputs(BaseModel):
    proposal: dict | None = None
    source: str = "local"
    supplements: list[tuple[str, list[str]]] = Field(default_factory=list)
    chunks: list[TextChunk] = Field(default_factory=list)
    findings: dict[UUID, list[Citation]] = Field(default_factory=dict)
    unavailable: set[UUID] = Field(default_factory=set)
    search_plan: RetrievalPlan | None = None
    draft: dict | None = None
    revised_answer: str | None = None
    comparison_draft: AskPaperResponse | None = None
    metric_groups: list[tuple[str, list[Citation]]] = Field(default_factory=list)
    mixed_splits: bool = False
    research_questions: list[tuple[str, list[UUID]]] = Field(default_factory=list)
    response: AskPaperResponse | None = None

    @classmethod
    def capture(cls, state: AgentState):
        draft = state.draft
        return cls(
            proposal=state.proposal,
            source=state.plan_source,
            supplements=list(state.supplements.items()),
            chunks=state.chunks,
            findings=state.findings,
            unavailable=state.unavailable,
            search_plan=state.search_plan,
            revised_answer=state.revised_answer,
            draft=dict(
                content=draft.content,
                provider=draft.provider,
                model=draft.model,
                finish_reason=draft.finish_reason,
            )
            if draft
            else None,
            metric_groups=state.metric_groups,
            mixed_splits=state.mixed_splits,
            research_questions=state.research_questions,
            comparison_draft=state.comparison_draft,
            response=state.response,
        ).model_dump(mode="json")


def versions(state: AgentState):
    docs = [state.paper] if state.paper else state.documents
    return {str(d.id): d.updated_at.timestamp() for d in docs}


class IncompatibleCheckpoint(Exception):
    pass


class Journal:
    def __init__(self, store: Checkpoints, record: RunRecord | None = None):
        self.store = store
        self.record = record
        self.state: AgentState | None = None
        self.started = time.monotonic()
        self.budget = 0.0
        self.committing = False

    async def begin(self, state: AgentState):
        state.managed = True
        self.state = state
        self.budget = 300 if state.documents else 90
        request = state.request.model_dump(mode="json", exclude={"llm_config"})
        request["session_id"] = str(state.session.id)
        if state.documents:
            request["scope"] = {
                "mode": "selected_documents",
                "document_ids": [str(d.id) for d in state.documents],
            }
        self.record = RunRecord(
            run_id=state.run_id,
            session_id=state.session.id,
            status="running",
            user_message_id=uuid4(),
            version=VERSION,
            snapshot={
                "request": request,
                "client_model": state.request.llm_config is not None,
                "versions": versions(state),
                "targets": list(map(str, state.targets)),
                "intent": state.context.intent,
                "budget": self.budget,
                "output": {},
                "answer_id": str(uuid4()),
            },
        )
        await self.store.save(self.record)

    def request(self):
        if self.record.version != VERSION:
            raise IncompatibleCheckpoint("工作流版本已变更，请重新提问。")
        try:
            return AgentChatRequest.model_validate(self.record.snapshot["request"])
        except (KeyError, ValueError) as exc:
            raise IncompatibleCheckpoint("任务参数无法恢复，请重新提问。") from exc

    def restore(self, state: AgentState, workflow):
        record = self.record
        saved = record.snapshot
        if (
            saved["versions"] != versions(state)
            or saved["targets"] != list(map(str, state.targets))
            or saved["intent"] != state.context.intent
        ):
            raise IncompatibleCheckpoint("文档版本或会话范围已变化，请重新提问。")
        self.state = state
        self.budget = saved["budget"]
        if self.budget <= 0:
            raise IncompatibleCheckpoint("任务执行时间已用尽，请重新提问。")
        state.managed = True
        state.remaining_seconds = self.budget
        state.local_only = saved["client_model"] and state.request.llm_config is None
        state.completed = list(record.completed)
        output = Outputs.model_validate(saved["output"])
        state.proposal = output.proposal
        state.plan_source = output.source
        state.supplements = dict(output.supplements)
        state.search_plan = output.search_plan
        state.chunks = output.chunks
        state.findings = output.findings
        state.unavailable = output.unavailable
        # A sibling may finish in memory before its own completion reaches the journal.
        # Never let such uncommitted data escape into synthesis or append duplicate hits.
        if state.proposal:
            for call in state.proposal["tasks"]:
                if call["tool"] + ":" + call["document"] not in state.completed:
                    if state.paper:
                        state.chunks = []
                    else:
                        doc = state.documents[int(call["document"][1:]) - 1]
                        state.findings.pop(doc.id, None)
                        state.unavailable.discard(doc.id)
        if "evidence_builder" in state.completed:
            state.packet = workflow.evidence_builder.build(
                state.paper.id, state.request.message, state.chunks
            )
        state.revised_answer = output.revised_answer
        if output.draft:
            config = (
                None if state.local_only else state.request.llm_config or workflow._env_llm_config()
            )
            state.draft = Draft(
                **output.draft, history=state.context.history, usage=None, config=config
            )
        state.metric_groups = output.metric_groups
        state.mixed_splits = output.mixed_splits
        state.research_questions = output.research_questions
        state.comparison_draft = output.comparison_draft
        state.response = output.response

    async def append(self, event: AgentChatEvent):
        rec = self.record
        if not rec or event.event == "token":
            return
        if event.event in ("plan_created", "plan_updated"):
            rec.pending = [k for k in event.payload["steps"] if k not in rec.completed]
            rec.snapshot["workflow"] = event.payload["intent"]
        if event.event == "tool_finished":
            name = event.payload["name"]
            if name not in rec.completed:
                rec.completed.append(name)
            if name in rec.pending:
                rec.pending.remove(name)
        if self.state and event.event in ("plan_created", "plan_updated", "tool_finished"):
            rec.snapshot["output"] = Outputs.capture(self.state)
        if self.state:
            rec.snapshot["budget"] = max(0, self.budget - (time.monotonic() - self.started))
        if event.event in TERMINALS:
            rec.status = TERMINALS[event.event]
            if event.event == "final":
                rec.answer_message_id = UUID(event.payload["message_id"])
            if rec.status != "paused":
                rec.snapshot = {}
                rec.pending = []
        if event.event == "run_resumed":
            rec.status = "running"
        event.sequence = len(rec.events) + 1
        # Replay progress, not the intermediate evidence payload or provisional tokens.
        stored = event
        if event.event == "tool_finished" and "citations" in event.payload:
            stored = event.model_copy(
                update={"payload": {k: v for k, v in event.payload.items() if k != "citations"}}
            )
        rec.events.append(stored)
        await self.store.save(rec)
