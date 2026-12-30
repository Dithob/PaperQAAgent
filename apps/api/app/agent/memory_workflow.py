"""Long-term memory integration shared by the document workflows."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from uuid import UUID

from app.agent import memory
from app.agent.runtime import AgentState, Node, StepResult
from app.models.schemas import AgentChatEvent, AskPaperResponse, MemoryCreate, MemoryScope
from app.services.storage import PaperRepository

logger = logging.getLogger(__name__)


class MemoryWorkflow:
    def __init__(self, repo: PaperRepository):
        self.repo = repo

    @staticmethod
    def _scope(state: AgentState) -> MemoryScope:
        return MemoryScope(project_id=state.session.project_id, paper_id=state.session.paper_id)

    async def enrich(self, state: AgentState) -> AsyncIterator[AgentChatEvent]:
        if not state.request.memory_enabled or state.context.intent in (
            "conversation_operation",
            "clarify",
        ):
            return
        try:
            items = await memory.recall(self.repo, self._scope(state), state.request.message)
        except Exception as exc:
            logger.warning("Memory recall unavailable: %s", type(exc).__name__)
            yield state.event("memory_unavailable", operation="read")
            return
        if items:
            state.memory_context = memory.describe(items)
            state.memory_hint = memory.query_hint(state.request.message, items)
            yield state.event("memory_retrieved", count=len(items), ids=[str(m.id) for m in items])

    def plan(self, user_id: UUID) -> tuple[Node, ...]:
        async def manage(state: AgentState):
            question = state.request.message
            scope = self._scope(state)
            category = memory.recall_question(question)
            ok = True
            if not state.request.memory_enabled:
                answer = "长期记忆已关闭。本轮未读取或写入记忆。"
            elif category:
                try:
                    items = await memory.recall(self.repo, scope, question, category=category)
                    if items:
                        yield state.event(
                            "memory_retrieved", count=len(items), ids=[str(m.id) for m in items]
                        )
                    answer = (
                        ("当前可用的相关记忆：\n" + memory.describe(items))
                        if items
                        else "当前范围没有符合条件的已确认记忆。"
                    )
                except Exception as exc:
                    logger.warning("Memory lookup unavailable: %s", type(exc).__name__)
                    ok = False
                    answer = "暂时无法查看记忆，请稍后重试。"
            else:
                declarations = memory.disclosures(question)
                changed = []
                try:
                    for kind, content, status in declarations:
                        data = MemoryCreate(
                            **scope.model_dump(),
                            category=kind,
                            content=content,
                            source_session_id=state.session.id,
                            source_message_id=user_id,
                        )
                        changed.append(await memory.save(self.repo, data, status=status))
                    pending = sum(m.status == "candidate" for m in changed)
                    active = sum(m.status == "active" for m in changed)
                    answer = (
                        "请说明要记住的内容。"
                        if not changed
                        else (
                            f"已生效 {active} 条，待确认 {pending} 条。"
                            + (
                                "请在「记忆」中确认后使用。"
                                if pending
                                else "可在「记忆」中查看和修改。"
                            )
                        )
                    )
                except ValueError as exc:
                    ok = False
                    answer = str(exc)
                except Exception as exc:
                    logger.warning("Memory write unavailable: %s", type(exc).__name__)
                    ok = False
                    answer = "未能完成保存，请在「记忆」中核对后重试。"
                for item in changed:
                    yield state.event(
                        "memory_saved", id=str(item.id), status=item.status, category=item.category
                    )
            state.response = AskPaperResponse(
                answer=answer,
                citations=[],
                confidence=0,
                abstained=not ok,
                provider="local",
                model="memory",
                session_id=state.session.id,
            )
            yield StepResult("长期记忆", ok=ok)

        return (Node("memory", "处理长期记忆", manage),)

    async def record_topic(
        self, state: AgentState, answer_id: UUID
    ) -> AsyncIterator[AgentChatEvent]:
        response = state.response
        if (
            not state.request.memory_enabled
            or not response
            or response.abstained
            or not response.citations
            or state.context.intent in ("clarify", "conversation_operation")
            or not memory.history_topic(state.request.message)
        ):
            return
        cited = {c.document_id for c in response.citations}
        docs = [(d.id, d.title) for d in state.documents if d.id in cited]
        if state.paper:
            docs = [(state.paper.id, state.paper.title)]
        if not docs:
            return
        # Save a research topic and provenance, never an unreviewed model conclusion.
        content = (
            "讨论过 "
            + "、".join(title[:65] for _, title in docs)[:380]
            + " · "
            + state.request.message[:360]
        )
        if memory.sensitive(content):
            return
        try:
            data = MemoryCreate(
                **self._scope(state).model_dump(),
                category="research_history",
                content=content,
                source_session_id=state.session.id,
                source_message_id=answer_id,
            )
            item = await memory.save(
                self.repo,
                data,
                documents=[i for i, _ in docs],
                evidence=[c.chunk_id for c in response.citations],
            )
        except Exception as exc:
            logger.warning("Research history unavailable: %s", type(exc).__name__)
            yield state.event("memory_unavailable", operation="write")
            return
        yield state.event(
            "memory_saved", id=str(item.id), status=item.status, category=item.category
        )
