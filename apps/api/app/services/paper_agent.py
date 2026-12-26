from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator
from uuid import UUID

from app.core.config import Settings
from app.models.schemas import (
    AgentChatEvent,
    AgentChatRequest,
    AgentSession,
    AskPaperResponse,
    EvidencePacket,
    GroundedAnswer,
    LLMConfig,
    PaperDetail,
)
from app.services.citation_verifier import CitationVerification, CitationVerifier
from app.services.evidence_builder import (
    EvidenceBuilder,
    claims_to_citations,
    evidence_to_citations,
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


class PaperChatAgent:
    def __init__(self, settings: Settings, repository: PaperRepository) -> None:
        self.settings = settings
        self.repository = repository
        self.retrieval = RetrievalService(repository)
        self.evidence_builder = EvidenceBuilder()
        self.citation_verifier = CitationVerifier()

    async def stream(self, request: AgentChatRequest) -> AsyncIterator[AgentChatEvent]:
        paper = await self.repository.get_paper(request.paper_id)
        if not paper:
            yield AgentChatEvent(event="error", payload={"message": "Paper not found."})
            return
        try:
            session = await self._session_for_request(request)
        except PermissionError:
            yield AgentChatEvent(
                event="error",
                payload={"message": "Session does not belong to the requested paper."},
            )
            return
        run = await self.repository.create_agent_run(
            session.id,
            paper.id,
            request.reasoning_level,
            request.strict_citations,
        )
        yield AgentChatEvent(
            event="run_started",
            run_id=run.id,
            session_id=session.id,
            payload={
                "paper_id": str(paper.id),
                "reasoning_level": request.reasoning_level,
                "strict_citations": request.strict_citations,
            },
        )

        try:
            if paper.parse_status != "ready":
                message = f"当前论文还不能问答，解析状态是 {paper.parse_status}。请等待解析完成或重新上传 PDF。"
                await self.repository.add_qa_message(paper.id, "user", request.message, [], session.id)
                await self.repository.add_qa_message(paper.id, "assistant", message, [], session.id)
                await self.repository.complete_agent_run(run.id, "failed", message)
                yield AgentChatEvent(
                    event="error",
                    run_id=run.id,
                    session_id=session.id,
                    payload={"message": message},
                )
                return

            await self.repository.add_qa_message(paper.id, "user", request.message, [], session.id)

            async for event in self._run_ready_paper(request, paper, session, run.id):
                yield event
        except Exception as exc:
            message = f"Agent failed ({type(exc).__name__}). Check model and retrieval settings."
            await self.repository.complete_agent_run(run.id, "failed", message)
            yield AgentChatEvent(
                event="error",
                run_id=run.id,
                session_id=session.id,
                payload={"message": message},
            )

    async def _run_ready_paper(
        self,
        request: AgentChatRequest,
        paper: PaperDetail,
        session: AgentSession,
        run_id: UUID,
    ) -> AsyncIterator[AgentChatEvent]:
        started = time.perf_counter()
        yield self._tool_event(run_id, session.id, "tool_started", "planner", "判断任务范围和推理深度")
        await self.repository.add_agent_run_step(
            run_id,
            "planner",
            "succeeded",
            f"scope={request.scope}, reasoning={request.reasoning_level}",
            elapsed_ms=_elapsed_ms(started),
        )
        yield self._tool_event(
            run_id,
            session.id,
            "tool_finished",
            "planner",
            "已限定为当前论文问答",
            {"scope": request.scope, "reasoning_level": request.reasoning_level},
        )

        retrieve_started = time.perf_counter()
        plan = self.retrieval.plan(request.message, request.reasoning_level, request.top_k)
        yield self._tool_event(
            run_id,
            session.id,
            "tool_started",
            "retrieve_passages",
            f"检索当前论文片段，top_k={plan.top_k}",
        )
        chunks = await self.retrieval.retrieve(
            paper.id,
            request.message,
            request.reasoning_level,
            request.top_k,
        )
        if paper.embedding_provider == "hash":
            chunks = offline_evidence(request.message, chunks)
        await self.repository.add_agent_run_step(
            run_id,
            "retrieve_passages",
            "succeeded",
            f"retrieved {len(chunks)} chunks",
            elapsed_ms=_elapsed_ms(retrieve_started),
            payload={"top_k": plan.top_k, "returned": len(chunks)},
        )
        yield self._tool_event(
            run_id,
            session.id,
            "tool_finished",
            "retrieve_passages",
            f"找到 {len(chunks)} 个候选证据片段",
            {"count": len(chunks)},
        )

        evidence_started = time.perf_counter()
        yield self._tool_event(run_id, session.id, "tool_started", "evidence_builder", "整理页码、坐标和片段")
        packet = self.evidence_builder.build(paper.id, request.message, chunks)
        citations = evidence_to_citations(packet)
        await self.repository.add_agent_run_step(
            run_id,
            "evidence_builder",
            "succeeded",
            f"built {len(packet.items)} evidence items",
            elapsed_ms=_elapsed_ms(evidence_started),
            payload={"evidence_count": len(packet.items)},
        )
        yield self._tool_event(
            run_id,
            session.id,
            "tool_finished",
            "evidence_builder",
            "证据包已生成",
            {"citations": [citation.model_dump(mode="json") for citation in citations]},
        )

        if not packet.items:
            answer = "无法从当前论文中找到足够证据回答这个问题。请换一种问法，或确认 PDF 已成功解析。"
            response = AskPaperResponse(
                answer=answer,
                citations=[],
                confidence=0.12,
                abstained=True,
                session_id=session.id,
                provider="local",
                model="evidence-fallback",
            )
            await self.repository.add_qa_message(paper.id, "assistant", answer, [], session.id)
            await self.repository.complete_agent_run(run_id, "succeeded")
            yield AgentChatEvent(
                event="final",
                run_id=run_id,
                session_id=session.id,
                payload=response.model_dump(mode="json"),
            )
            return

        model_started = time.perf_counter()
        selected_config = request.llm_config or self._env_llm_config()
        yield self._tool_event(run_id, session.id, "tool_started", "answer_with_citations", "基于证据调用回答模型")
        history = await self._history_summary(session.id)
        structured_answer = None
        structured_verification = None
        if selected_config:
            provider = selected_config.provider
            model = selected_config.model
            usage = None
            finish_reason = None
            content = ""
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
                        yield AgentChatEvent(
                            event="token",
                            run_id=run_id,
                            session_id=session.id,
                            payload={"delta": delta.text},
                        )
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
                        logger.warning("Streaming answer failed, retrying without streaming: %s", type(exc).__name__)
            if not request.stream or not content.strip():
                # Not requested, or the provider produced nothing while
                # streaming: fall back to the non-streaming grounded-answer call.
                result = await answer_with_evidence(selected_config, paper, packet, history)
                content = result.content
                usage = result.usage if result.usage else usage
                finish_reason = result.finish_reason or finish_reason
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
            answer = self._local_answer(packet)
            citations = evidence_to_citations(packet)
            provider = "local"
            model = "evidence-fallback"
            usage = None
            finish_reason = None
        await self.repository.add_agent_run_step(
            run_id,
            "answer_with_citations",
            "succeeded",
            f"answered with {provider}/{model}",
            elapsed_ms=_elapsed_ms(model_started),
            payload={"provider": provider, "model": model},
        )
        yield self._tool_event(
            run_id,
            session.id,
            "tool_finished",
            "answer_with_citations",
            f"模型已生成回答：{provider}/{model}",
            {"provider": provider, "model": model},
        )

        verify_started = time.perf_counter()
        yield self._tool_event(run_id, session.id, "tool_started", "citation_verifier", "检查答案是否包含页码引用")
        abstained = bool(structured_answer and structured_answer.abstained)
        # A structured answer is judged claim by claim; a prose answer can only
        # be judged page by page.
        verification = (
            structured_verification
            if structured_verification is not None
            else self.citation_verifier.verify(answer, packet, request.strict_citations)
        )
        corrected = False
        if request.strict_citations and not verification.ok:
            if selected_config is not None:
                revision_started = time.perf_counter()
                yield self._tool_event(
                    run_id, session.id, "tool_started", "citation_revision", "引用校验未通过，请求修订一次"
                )
                revised = await self._revise_answer(
                    selected_config, paper, packet, history, answer, verification.detail
                )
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
                    payload={"previous_failure": verification.detail, "corrected": corrected},
                )
                yield self._tool_event(
                    run_id,
                    session.id,
                    "tool_finished",
                    "citation_revision",
                    "修订后的回答通过引用校验" if corrected else "修订后仍未通过引用校验",
                    {"corrected": corrected},
                )
        if request.strict_citations and not verification.ok:
            answer = self._strict_fallback(packet, verification.detail)
            citations = evidence_to_citations(packet)
            verification = self.citation_verifier.verify(answer, packet, request.strict_citations)
            abstained = not verification.ok
            corrected = True
            # The returned text is now a verbatim evidence summary.
            structured_answer = None
        confidence = evidence_coverage(packet, structured_answer, verification)
        await self.repository.add_agent_run_step(
            run_id,
            "citation_verifier",
            "succeeded" if verification.ok else "failed",
            verification.detail,
            elapsed_ms=_elapsed_ms(verify_started),
            payload={"cited_pages": verification.cited_pages},
        )
        yield self._tool_event(
            run_id,
            session.id,
            "tool_finished",
            "citation_verifier",
            verification.detail,
            {"ok": verification.ok, "cited_pages": verification.cited_pages},
        )

        response = AskPaperResponse(
            answer=answer,
            citations=citations,
            confidence=confidence,
            abstained=abstained,
            session_id=session.id,
            provider=provider,
            model=model,
            usage=usage,
            finish_reason=finish_reason,
            corrected=corrected,
        )
        await self.repository.add_qa_message(
            paper.id,
            "assistant",
            answer,
            [citation.model_dump(mode="json") for citation in citations],
            session.id,
        )
        await self.repository.complete_agent_run(run_id, "succeeded")
        yield AgentChatEvent(
            event="final",
            run_id=run_id,
            session_id=session.id,
            payload=response.model_dump(mode="json"),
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

    async def _session_for_request(self, request: AgentChatRequest) -> AgentSession:
        if request.session_id:
            session = await self.repository.get_qa_session(request.session_id)
            if session:
                if session.paper_id != request.paper_id:
                    raise PermissionError("Session does not belong to the requested paper.")
                return session
        title = _trim_title(request.message)
        return await self.repository.create_qa_session(request.paper_id, title)

    async def _history_summary(self, session_id: UUID) -> str:
        messages = await self.repository.list_qa_messages(session_id)
        recent = messages[-6:]
        return "\n".join(f"{message.role}: {_trim(message.content, 300)}" for message in recent)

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
    def _local_answer(packet) -> str:
        lines = ["基于当前论文中检索到的证据，可以先给出以下回答：", ""]
        for index, item in enumerate(packet.items[:4], start=1):
            lines.append(f"{index}. 第 {item.page_number} 页相关片段显示：{_trim(item.text, 420)} [p.{item.page_number}]")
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
            lines.append(f"{index}. {_trim(item.text, 360)} [p.{item.page_number}]")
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


def _trim_title(message: str) -> str:
    return _trim(message, 80)
