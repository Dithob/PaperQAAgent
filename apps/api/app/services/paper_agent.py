from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import aclosing
from uuid import UUID

from anyio import CancelScope

from app.agent import memory
from app.agent.checkpoint import IncompatibleCheckpoint, Journal
from app.agent.context import build_context
from app.agent.memory_workflow import MemoryWorkflow
from app.agent.multi_document import MultiDocumentWorkflow
from app.agent.planner import ResearchPlanner, research_intent
from app.agent.project_scope import project_context, resolve_scope
from app.agent.runtime import AgentEngine, AgentState
from app.agent.single_document import SingleDocumentWorkflow, evidence_coverage
from app.core.config import Settings
from app.models.schemas import AgentChatEvent, AgentChatRequest
from app.services.storage import PaperRepository

__all__ = ["PaperChatAgent", "evidence_coverage"]

logger = logging.getLogger(__name__)
# FastAPI creates one facade per request. Guard the whole turn across those facades.
_active_sessions: set[UUID] = set()


class PaperChatAgent:
    def __init__(self, settings: Settings, repository: PaperRepository) -> None:
        self.repository = repository
        self.workflow = SingleDocumentWorkflow(settings, repository)
        self.multi = MultiDocumentWorkflow(self.workflow)
        self.planner = ResearchPlanner(self.multi)
        self.engine = AgentEngine(repository)
        self.memory = MemoryWorkflow(repository)

    async def stream(
        self, request: AgentChatRequest, journal: Journal | None = None
    ) -> AsyncIterator[AgentChatEvent]:
        resume = journal.record if journal else None
        memory_turn = memory.is_memory_turn(request.message)
        if memory_turn and memory.sensitive(request.message):
            yield AgentChatEvent(
                event="error", payload={"message": "检测到疑似凭据，请移除后再试。"}
            )
            return
        paper = None
        documents = []
        session = (
            await self.repository.get_qa_session(request.session_id) if request.session_id else None
        )
        if request.session_id and (
            not session
            or session.project_id != request.project_id
            or session.paper_id != request.paper_id
        ):
            yield AgentChatEvent(
                event="error",
                payload={
                    "code": "session_mismatch",
                    "message": "Session does not belong to the requested paper or project.",
                },
            )
            return
        if request.project_id:
            try:
                documents = await resolve_scope(request, session, self.repository)
            except ValueError as exc:
                yield AgentChatEvent(
                    event="error", payload={"code": "invalid_scope", "message": str(exc)}
                )
                return
        else:
            paper = await self.repository.get_paper(request.paper_id)
            if not paper:
                yield AgentChatEvent(event="error", payload={"message": "Paper not found."})
                return
        ids = [d.id for d in documents]
        if not session:
            title = " ".join(request.message.split())
            session = await self.repository.create_qa_session(
                request.paper_id,
                title if len(title) <= 80 else title[:77].rstrip() + "...",
                project_id=request.project_id,
                document_ids=ids,
            )
        if not resume:
            prior = await self.repository.checkpoints.latest(session.id)
            busy = prior and prior.status in ("running", "paused")
        else:
            busy = False
        if busy or session.id in _active_sessions:
            yield AgentChatEvent(
                event="error",
                payload={
                    "code": "session_busy",
                    "message": "This session already has a running request.",
                },
            )
            return
        _active_sessions.add(session.id)
        run_id = resume.run_id if resume else None
        try:
            messages = await self.repository.list_qa_messages(session.id)
            if resume:
                messages = messages[
                    : next(
                        (i for i, m in enumerate(messages) if m.id == resume.user_message_id),
                        len(messages),
                    )
                ]
            history = memory.document_turns(messages)
            if documents:
                context, targets = project_context(request.message, documents, history)
            else:
                context, targets = build_context(request.message, history), []
            scope = {"document_ids": ids, "target_ids": targets}
            if not resume:
                run = await self.repository.create_agent_run(
                    session.id,
                    request.paper_id,
                    request.reasoning_level,
                    request.strict_citations,
                    **scope,
                )
                run_id = run.id
            state = AgentState(
                run_id, request, paper, session, context, documents=documents, targets=targets
            )
            if journal:
                if resume:
                    journal.restore(state, self.workflow)
                else:
                    await journal.begin(state)
            user_id = await self.repository.add_qa_message(
                request.paper_id,
                "user",
                request.message,
                [],
                session.id,
                message_id=journal.record.user_message_id if journal else None,
                **scope,
            )
            if not resume or not any(e.event == "run_started" for e in resume.events):
                yield state.event(
                    "run_started",
                    paper_id=str(paper.id) if paper else None,
                    project_id=str(request.project_id) if request.project_id else None,
                    document_ids=list(map(str, ids)),
                    target_ids=list(map(str, targets)),
                    reasoning_level=request.reasoning_level,
                    strict_citations=request.strict_citations,
                    user_message_id=str(user_id),
                )
            if resume:
                yield state.event(
                    "run_resumed", completed=list(state.completed), local_only=state.local_only
                )
            if paper and paper.parse_status != "ready" and not memory_turn:
                message = f"当前文档还不能问答，解析状态是 {paper.parse_status}。请等待解析完成或重新上传文档。"
                await self.repository.add_qa_message(paper.id, "assistant", message, [], session.id)
                if not journal:
                    await self.repository.complete_agent_run(run_id, "failed", message)
                terminal = AgentChatEvent(
                    event="error",
                    run_id=run_id,
                    session_id=session.id,
                    payload={"message": message},
                )
            else:
                if not resume:
                    yield state.event("context_loaded", message_count=len(messages))
                if state.response is None:
                    if memory_turn:
                        plan = self.memory.plan(user_id)
                    else:
                        async for event in self.memory.enrich(state):
                            if not resume:
                                yield event
                        if context.focus and not resume:
                            yield state.event(
                                "query_rewritten", query=context.query, focus=context.focus
                            )
                        intent = research_intent(state)
                        if intent:
                            if not state.proposal:
                                yield state.event("planning_started", intent=intent)
                            plan = await self.planner.build(state, intent)
                        else:
                            plan = self.workflow.plan(state)
                    async with aclosing(self.engine.run(state, plan)) as events:
                        async for event in events:
                            yield event
                response = state.response
                assert response is not None
                payload = response.model_dump(mode="json")
                if journal:
                    journal.committing = True
                answer_id = await self.repository.add_qa_message(
                    request.paper_id,
                    "assistant",
                    response.answer,
                    payload["citations"],
                    session.id,
                    message_id=UUID(journal.record.snapshot["answer_id"]) if journal else None,
                    **scope,
                )
                payload["message_id"] = str(answer_id)
                if not memory_turn:
                    async for event in self.memory.record_topic(state, answer_id):
                        yield event
                if not journal:
                    await self.repository.complete_agent_run(run_id, "succeeded")
                terminal = AgentChatEvent(
                    event="final", run_id=run_id, session_id=session.id, payload=payload
                )
        except (asyncio.CancelledError, GeneratorExit):
            if run_id and not journal:
                with CancelScope(shield=True):
                    await self.repository.complete_agent_run(run_id, "cancelled", "Stream closed.")
            raise
        except IncompatibleCheckpoint as exc:
            terminal = AgentChatEvent(
                event="error",
                run_id=run_id,
                session_id=session.id,
                payload={"code": "incompatible_checkpoint", "message": str(exc)},
            )
        except Exception as exc:
            message = f"Agent failed ({type(exc).__name__}). Check model and retrieval settings."
            logger.warning("Agent run failed: %s", type(exc).__name__)
            if run_id and not journal:
                await self.repository.complete_agent_run(run_id, "failed", message)
            terminal = AgentChatEvent(
                event="error",
                run_id=run_id,
                session_id=session.id,
                payload={"message": message},
            )
        finally:
            _active_sessions.discard(session.id)
        yield terminal
