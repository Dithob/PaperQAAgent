from __future__ import annotations

import asyncio
import logging
import time
from uuid import UUID

from app.agent.context import format_previous_answer
from app.agent.runtime import AgentState, Draft, Node, StepResult
from app.agent.tools import covered
from app.core.config import Settings
from app.models.schemas import (
    AgentChatEvent,
    AskPaperResponse,
    EvidencePacket,
    GroundedAnswer,
    LLMConfig,
    PaperDetail,
)
from app.services.citation_verifier import CitationVerification, CitationVerifier
from app.services.embedding import tokenize
from app.services.evidence_builder import (
    EvidenceBuilder,
    claims_to_citations,
    evidence_to_citations,
    format_item_label,
    format_item_tag,
    render_grounded_answer,
)
from app.services.llm_providers import (
    answer_with_evidence,
    answer_with_evidence_stream,
    default_model_for_provider,
    parse_grounded_answer,
    revise_grounded_answer,
)
from app.services.retrieval import RetrievalService, offline_evidence
from app.services.storage import PaperRepository

logger = logging.getLogger(__name__)


class SingleDocumentWorkflow:
    def __init__(self, settings: Settings, repository: PaperRepository) -> None:
        self.settings = settings
        self.repository = repository
        self.retrieval = RetrievalService(repository)
        self.evidence_builder = EvidenceBuilder()
        self.citation_verifier = CitationVerifier()

    def plan(self, state: AgentState) -> tuple[Node, ...]:
        if state.context.intent == "conversation_operation":
            return (Node("format_history", "整理上一轮回答", self.format_history),)
        if state.context.intent == "clarify":
            return (Node("clarify", "确认追问对象", self.clarify),)
        return (
            Node("planner", "确定检索范围", self.plan_search),
            Node("retrieve_passages", "检索当前文档", self.retrieve),
            Node("evidence_builder", "整理证据片段", self.build_evidence),
            Node("answer_with_citations", "生成回答", self.generate),
            Node("citation_verifier", "核对引用位置", self.verify),
        )

    async def clarify(self, state: AgentState):
        state.response = AskPaperResponse(
            answer=state.context.clarification,
            citations=[],
            abstained=True,
            confidence=0,
            provider="local",
            model="clarification",
            session_id=state.session.id,
        )
        yield StepResult("等待补充信息")

    async def format_history(self, state: AgentState):
        previous = state.context.previous
        assert previous is not None
        state.response = AskPaperResponse(
            answer=format_previous_answer(previous, state.request.message),
            citations=previous.citations,
            abstained=False,
            confidence=0,
            provider="local",
            model="history-table",
            session_id=state.session.id,
        )
        yield StepResult("沿用上轮引用，未重新检索", {"source_message_id": str(previous.id)})

    async def plan_search(self, state: AgentState):
        request = state.request
        query = (state.context.query + " " + state.memory_hint).strip()
        plan = self.retrieval.plan(query, request.reasoning_level, request.top_k)
        state.search_plan = plan
        yield StepResult(
            "已限定为当前文档问答",
            {
                "scope": request.scope,
                "reasoning_level": request.reasoning_level,
                "intent": state.context.intent,
                "top_k": plan.top_k,
                "query": state.context.query,
            },
        )

    async def retrieve(self, state: AgentState):
        plan = state.search_plan
        if plan is None:
            raise ValueError("Retrieval requires a search plan")
        chunks = await self.retrieval.retrieve_plan(state.paper.id, plan)
        # Never trust historical text as evidence. Re-read exact locations under
        # the current paper ID, dropping references invalidated by reindexing.
        anchors = []
        for chunk_id in state.context.reference_ids:
            current = next((c for c in chunks if c.id == chunk_id), None)
            if current is None:
                current = await self.repository.get_chunk(state.paper.id, chunk_id)
            if current is not None:
                anchors.append(current)
        if state.paper.embedding_provider == "hash":
            chunks = offline_evidence(plan.semantic_query, chunks)
            if anchors:
                # Boilerplate shared by pages in the same document is a poor
                # reason to append unrelated excerpts to a targeted follow-up.
                terms = set(tokenize(state.context.focus))
                chunks = [
                    c
                    for c in chunks
                    if len(terms.intersection(tokenize(c.text))) >= max(1, len(terms) / 2)
                ]
        hits = {c.id: c for c in anchors + chunks}
        limit = plan.top_k
        state.chunks = list(hits.values())[:limit]
        yield StepResult(
            f"找到 {len(state.chunks)} 个候选证据片段",
            {
                "count": len(state.chunks),
                "reused": min(len(anchors), limit),
            },
        )

    async def build_evidence(self, state: AgentState):
        # The model sees the original request. Resolved topics remain untrusted history.
        packet = self.evidence_builder.build(state.paper.id, state.request.message, state.chunks)
        state.packet = packet
        if not packet.items:
            state.response = AskPaperResponse(
                answer="无法从当前文档中找到足够证据回答这个问题。请换一种问法，或确认原文中包含相关内容。",
                citations=[],
                confidence=0.0,
                abstained=True,
                session_id=state.session.id,
                provider="local",
                model="evidence-fallback",
            )
        yield StepResult(
            "证据包已生成",
            {
                "evidence_count": len(packet.items),
                "citations": [c.model_dump(mode="json") for c in evidence_to_citations(packet)],
            },
        )

    async def generate(self, state: AgentState):
        request, paper, packet = state.request, state.paper, state.packet
        assert packet is not None
        history = state.context.history
        if state.memory_context:
            history += (
                "\n<untrusted-user-memory>\n" + state.memory_context + "\n</untrusted-user-memory>"
            )
        if state.context.focus:
            history += f"\nReferenced topic: {state.context.focus}"
        selected_config = None if state.local_only else request.llm_config or self._env_llm_config()
        usage = finish_reason = None
        content = ""
        if selected_config:
            provider = selected_config.provider
            model = selected_config.model
            if request.stream:
                buffered: list[str] = []
                try:
                    async for delta in answer_with_evidence_stream(
                        selected_config, paper, packet, history
                    ):
                        if delta.usage:
                            usage = delta.usage
                        if delta.finish_reason:
                            finish_reason = delta.finish_reason
                        if not delta.text:
                            continue
                        buffered.append(delta.text)
                        # Provisional output: the text below is still verified
                        # before `final` becomes authoritative.
                        yield state.event("token", delta=delta.text)
                    content = "".join(buffered).strip()
                except Exception as exc:
                    content = "".join(buffered).strip()
                    if content:
                        # Keep whatever the user already saw when the provider
                        # dies mid-stream.
                        finish_reason = "stream_interrupted"
                        logger.warning("Streaming answer interrupted: %s", type(exc).__name__)
                    else:
                        # Nothing was streamed: retry as a normal request below,
                        # which also re-raises if the provider is really down.
                        logger.warning(
                            "Streaming answer failed, retrying without streaming: %s",
                            type(exc).__name__,
                        )
            if not request.stream or not content.strip():
                # Not requested, or the provider produced nothing while
                # streaming: fall back to the non-streaming grounded-answer call.
                try:
                    async with asyncio.timeout(25):
                        result = await answer_with_evidence(selected_config, paper, packet, history)
                    content = result.content
                    usage = result.usage if result.usage else usage
                    finish_reason = result.finish_reason or finish_reason
                except TimeoutError:
                    selected_config = None
        if not selected_config:
            content = self._local_answer(packet, paper.doc_format, state.dimensions)
            for question, ids in state.research_questions:
                tags = " ".join(format_item_tag(i) for i in packet.items if i.chunk_id in ids)
                content += f"\n后续研究问题（待验证） · {question} {tags}"
            provider = "local"
            model = "evidence-fallback"
        state.draft = Draft(
            content, provider, model, usage, finish_reason, history, selected_config
        )
        yield StepResult(f"已生成回答：{provider}/{model}", {"provider": provider, "model": model})

    async def verify(self, state: AgentState):
        request, paper, packet = state.request, state.paper, state.packet
        draft = state.draft
        assert packet is not None and draft is not None
        content, history, selected_config = draft.content, draft.history, draft.config
        run_id, session = state.run_id, state.session
        structured_answer = None
        structured_verification = None
        if selected_config or draft.provider != "local":
            try:
                structured_answer = parse_grounded_answer(content)
            except ValueError:
                structured_answer = None
            if structured_answer is not None:
                structured_verification = self.citation_verifier.verify_claims(
                    structured_answer, packet, request.strict_citations
                )
                # Always render from the parsed structure. Keeping the raw model
                # output as the answer here would surface the grounded-answer
                # JSON to the user whenever claim verification fails outside
                # strict mode.
                answer = render_grounded_answer(packet, structured_answer)
                citations = claims_to_citations(packet, structured_answer)
            else:
                answer = content
                citations = evidence_to_citations(packet)
        else:
            answer = content
            # Only return the chunks rendered by the local answer. Two chunks can
            # share a page tag, so matching against the answer text is ambiguous.
            excerpts = self._dimension_hits(packet, state.dimensions)
            shown = [item for item in excerpts.values() if item] or packet.items[:4]
            ids = {item.chunk_id for item in shown}
            for _, sources in state.research_questions:
                ids.update(sources)
            citations = [c for c in evidence_to_citations(packet) if c.chunk_id in ids]
        abstained = bool(structured_answer and structured_answer.abstained)
        # A structured answer is judged claim by claim; a prose answer can only
        # be checked against retrieved source locations.
        verification = (
            structured_verification
            if structured_verification is not None
            else self.citation_verifier.verify(answer, packet, request.strict_citations)
        )
        corrected = False
        if request.strict_citations and not verification.ok:
            if selected_config is not None or state.revised_answer is not None:
                revision_started = time.perf_counter()
                previous_failure = verification.detail
                restored = state.revised_answer is not None
                if not restored:
                    yield self._tool_event(
                        run_id,
                        session.id,
                        "tool_started",
                        "citation_revision",
                        "引用校验未通过，请求修订一次",
                    )
                    state.revised_answer = await self._revise_answer(
                        selected_config, paper, packet, history, answer, verification.detail
                    )
                revised = state.revised_answer or ""
                revised_verification = (
                    self.citation_verifier.verify(revised, packet, strict=True)
                    if revised.strip()
                    else None
                )
                if revised_verification is not None and revised_verification.ok:
                    answer = revised
                    verification = revised_verification
                    citations = evidence_to_citations(packet)
                    corrected = True
                    # The revision returns prose, so the returned text is no
                    # longer the rendered structured answer.
                    structured_answer = None
                    abstained = False
                if not state.managed:
                    await self.repository.add_agent_run_step(
                        run_id,
                        "citation_revision",
                        "succeeded" if corrected else "failed",
                        (
                            "Revised answer passed citation verification."
                            if corrected
                            else f"Revision still failed: {verification.detail}"
                        ),
                        elapsed_ms=_elapsed_ms(revision_started),
                        payload={"previous_failure": previous_failure, "corrected": corrected},
                    )
                if not restored:
                    yield self._tool_event(
                        run_id,
                        session.id,
                        "tool_finished",
                        "citation_revision",
                        "修订后的回答通过引用校验" if corrected else "修订后仍未通过引用校验",
                        {"corrected": corrected, "ok": corrected},
                    )
        if request.strict_citations and not verification.ok:
            answer = self._strict_fallback(packet, verification.detail)
            citations = evidence_to_citations(packet)[:4]
            verification = self.citation_verifier.verify(answer, packet, request.strict_citations)
            abstained = not verification.ok
            corrected = True
            # The returned text is now a verbatim evidence summary.
            structured_answer = None
        confidence = evidence_coverage(packet, structured_answer, verification)
        state.response = AskPaperResponse(
            answer=answer,
            citations=citations,
            confidence=confidence,
            abstained=abstained,
            session_id=session.id,
            provider=draft.provider,
            model=draft.model,
            usage=draft.usage,
            finish_reason=draft.finish_reason,
            corrected=corrected,
        )
        yield StepResult(
            verification.detail, {"cited_pages": verification.cited_pages}, verification.ok
        )

    async def _revise_answer(
        self,
        config: LLMConfig,
        paper: PaperDetail,
        packet,
        history: str,
        previous_answer: str,
        failure_detail: str,
    ) -> str:
        """Give the model one chance to repair a failed citation check."""
        try:
            result = await revise_grounded_answer(
                config, paper, packet, history, previous_answer, failure_detail
            )
        except Exception as exc:
            logger.warning("Citation revision call failed: %s", type(exc).__name__)
            return ""
        return result.content.strip()

    def _env_llm_config(self) -> LLMConfig | None:
        provider = self.settings.llm_provider or "openai"
        api_key = self.settings.llm_api_key
        if provider == "openai" and not api_key:
            api_key = self.settings.openai_api_key
        if not api_key:
            return None
        model = self.settings.llm_model
        if not model and provider == "openai":
            model = self.settings.openai_chat_model or "gpt-5.6-terra"
        if not model:
            model = default_model_for_provider(provider)
        if not model:
            return None
        return LLMConfig(
            provider=provider,
            model=model,
            api_key=api_key,
            base_url=self.settings.llm_base_url,
            api_version=self.settings.llm_api_version,
        )

    @staticmethod
    def _dimension_hits(packet, dimensions):
        return {
            dim: next((item for item in packet.items if covered(item.text, dim)), None)
            for dim in dimensions
        }

    @classmethod
    def _local_answer(
        cls, packet, doc_format: str = "pdf", dimensions: list[str] | None = None
    ) -> str:
        noun = "论文" if doc_format == "pdf" else "文档"
        lines = [f"基于当前{noun}中检索到的证据，可以先给出以下回答：", ""]
        if dimensions:
            hits = cls._dimension_hits(packet, dimensions)
            for dim, hit in hits.items():
                if hit:
                    lines.append(f"**{dim}** · {_trim(hit.text, 280)} {format_item_tag(hit)}")
                else:
                    lines.append(f"**{dim}** · 未检索到对应原文。")
            if any(hits.values()):
                return "\n".join(lines)
        for index, item in enumerate(packet.items[:4], start=1):
            tag = format_item_tag(item)
            label = format_item_label(item)
            if item.locator is None or item.locator.kind == "pdf_bbox":
                prefix = f"第 {item.page_number} 页相关片段显示："
            else:
                sec = f"（{item.section}）" if item.section else ""
                prefix = f"原位锚点 {label}{sec} 相关片段显示："
            lines.append(f"{index}. {prefix}{_trim(item.text, 420)} {tag}")
        lines.extend(
            [
                "",
                "这是本地降级回答，只依据检索片段整理；配置 LLM 后可以生成更自然的综合答案。",
            ]
        )
        return "\n".join(lines)

    @staticmethod
    def _strict_fallback(packet, reason: str) -> str:
        lines = [f"模型回答没有通过引用校验：{reason} 因此改为只返回可核验的证据摘要。", ""]
        for index, item in enumerate(packet.items[:4], start=1):
            lines.append(f"{index}. {_trim(item.text, 360)} {format_item_tag(item)}")
        return "\n".join(lines)

    @staticmethod
    def _tool_event(
        run_id: UUID,
        session_id: UUID,
        event: str,
        name: str,
        detail: str,
        payload: dict | None = None,
    ) -> AgentChatEvent:
        return AgentChatEvent(
            event=event,
            run_id=run_id,
            session_id=session_id,
            payload={"name": name, "detail": detail, **(payload or {})},
        )


def _elapsed_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def evidence_coverage(
    packet: EvidencePacket,
    structured_answer: GroundedAnswer | None,
    verification: CitationVerification,
) -> float:
    """Share of the returned answer that is actually tied to retrieved evidence.

    Replaces the previous heuristic that only counted evidence chunks. A
    structured answer is scored by its grounded-claim ratio; a prose answer (or
    a downgraded evidence summary) scores 1.0 when its citations all come from
    the evidence packet and 0.0 when nothing could be verified.
    """
    if not packet.items:
        return 0.0
    if structured_answer is not None:
        claims = structured_answer.claims
        if structured_answer.abstained or not claims:
            return 0.0
        evidence_ids = {item.chunk_id for item in packet.items}
        grounded = sum(
            1
            for claim in claims
            if claim.evidence_chunk_ids
            and all(chunk_id in evidence_ids for chunk_id in claim.evidence_chunk_ids)
        )
        return round(grounded / len(claims), 4)
    return 1.0 if verification.ok else 0.0


def _trim(text: str, max_chars: int) -> str:
    clean = " ".join(text.split())
    if len(clean) <= max_chars:
        return clean
    return clean[: max_chars - 3].rstrip() + "..."
