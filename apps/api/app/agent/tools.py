"""Read-only, scoped research tools. A model can choose searches, never executable code."""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.agent.runtime import MAX_RETRIES, AgentState, Node, StepResult
from app.models.schemas import Citation, TextChunk
from app.services.retrieval import RetrievalService, offline_evidence

logger = logging.getLogger(__name__)

DIMENSIONS = {
    "背景": r"背景|摘要|引言|abstract|introduction|background|motivation",
    "方法": r"方法|模型|机制|架构|策略|method|model|architecture|approach",
    "创新": r"创新|贡献|novel|contribut|innovation",
    "数据集": r"数据集|数据来源|dataset|corpus|benchmark",
    "参数量": r"参数|parameter",
    "实验结果": r"结果|实验|消融|ablation|指标|性能|准确|精度|精确率|召回率|得分|效果|result|performance|precision|recall|accuracy|f1|score|percent|%",
    "结论": r"结论|conclusion|concluding",
    "局限": r"局限|不足|未来工作|future work|限制|缺点|limitation|weakness|untested|excluded|未验证|not evaluated",
    "成本": r"成本|算力|耗时|延迟|cost|latency|training time",
}
OVERVIEW = re.compile(
    r"比较|对比|异同|区别|差异|总结|分析|综述|概括|compare|contrast|summari|differ", re.I
)


def dimensions(question: str) -> list[str]:
    return [name for name, pattern in DIMENSIONS.items() if re.search(pattern, question, re.I)]


# Suggestions are hypotheses. Attach only chunks explicitly discussing a limitation.
_GAP_PROBES = (
    (
        r"数据|泛化|语料|dataset|corpus|generaliz|domain",
        "换用独立数据集或不同领域的样本，结论能否复现？",
    ),
    (
        r"开销|成本|效率|延迟|显存|latency|cost|memory|efficien",
        "在同一硬件上限制延迟和显存后，性能优势能否保持？",
    ),
    (
        r"消融|模块|组件|ablation|component|module",
        "固定训练条件并逐一移除模块，哪些组件带来了稳定收益？",
    ),
    (
        r"样本量|方差|随机种子|variance|seed|sample size",
        "扩大样本量并重复多次训练，结果的波动范围有多大？",
    ),
)

SUMMARY = ("背景", "方法", "实验结果", "结论")


class SearchCall(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    document: str = Field(pattern=r"^D(?:[1-9]|1[0-2])$")
    tool: Literal[
        "search_document",
        "summarize_document",
        "extract_method",
        "extract_experiment",
        "analyze_document",
    ]
    dimensions: list[str] = Field(default_factory=list, max_length=len(DIMENSIONS))
    keywords: str = Field(default="", max_length=120)
    # Searches form the root layer. The engine adds the mandatory dependent stages.
    depends_on: list[str] = Field(default_factory=list, max_length=0)


class Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    tasks: list[SearchCall] = Field(min_length=1, max_length=12)


@dataclass(frozen=True)
class SearchTool:
    description: str
    cues: str = ""


def targets(state: AgentState):
    if state.paper:
        return {"D1": state.paper}
    return {f"D{i}": doc for i, doc in enumerate(state.documents, 1) if doc.id in state.targets}


def covered(text: str, dimension: str) -> bool:
    return bool(re.search(DIMENSIONS[dimension], text, re.I))


def diverse(chunks: list[TextChunk], dims: list[str], limit: int) -> list[TextChunk]:
    """Reserve space for a passage from each requested facet before filling by rank."""
    ranked = {}
    for dim in dims:
        hit = next((c for c in chunks if covered(c.text, dim)), None)
        if hit:
            ranked[hit.id] = hit
    for chunk in chunks:
        ranked.setdefault(chunk.id, chunk)
    return list(ranked.values())[:limit]


class ToolRegistry:
    # Only these calls are exposed to the planner. Post-processing is server-owned.
    searches = {
        "search_document": SearchTool("Find passages for a focused question"),
        "summarize_document": SearchTool(
            "Cover the paper from abstract to conclusion",
            "abstract introduction overview conclusion 摘要 结论",
        ),
        "extract_method": SearchTool(
            "Extract architecture, methods and contributions",
            "architecture method methodology algorithm framework 方法 架构",
        ),
        "extract_experiment": SearchTool(
            "Extract datasets, experimental settings and metrics",
            "experiment results evaluation dataset benchmark 实验 指标",
        ),
        "analyze_document": SearchTool("Investigate multiple research dimensions"),
    }

    def __init__(self, retrieval: RetrievalService):
        self.retrieval = retrieval

    def validate(self, state: AgentState, proposal: Proposal):
        allowed = targets(state)
        if len(proposal.tasks) != len(allowed) or {t.document for t in proposal.tasks} != set(
            allowed
        ):
            raise ValueError("Expected one independent call per targeted document")
        for task in proposal.tasks:
            if task.tool not in self.searches or not set(task.dimensions) <= DIMENSIONS.keys():
                raise ValueError("Unsupported research tool or dimension")
            if task.keywords and task.keywords.casefold() not in state.context.query.casefold():
                raise ValueError("Only question terms may be highlighted")

    def search_node(self, state: AgentState, call: SearchCall, *, retry=False) -> Node:
        document = targets(state)[call.document]
        index = int(call.document[1:])
        tool = self.searches[call.tool]
        dims = call.dimensions
        label = "supplement_search" if retry else call.tool
        meta = dict(document_id=str(document.id), title=document.title[:100], index=index)

        async def execute(current: AgentState):
            if targets(current).get(call.document) != document:
                raise ValueError("Document scope changed")
            chunks = []
            failed = document.parse_status != "ready"
            if not failed:
                try:
                    async with asyncio.timeout(25):
                        chunks = await self._read(
                            current, document.id, document.embedding_provider, tool, call, retry
                        )
                except Exception as exc:
                    logger.warning("Document search failed: %s", type(exc).__name__)
                    failed = True
            if not retry and failed:
                current.unavailable.add(document.id)
            if current.paper:
                existing = {c.id for c in current.chunks}
                current.chunks = diverse(
                    current.chunks + chunks, current.dimensions, current.request.top_k or 12
                )
            else:
                findings = current.findings.setdefault(document.id, [])
                existing = {c.chunk_id for c in findings}
                for c in chunks:
                    if c.id in existing:
                        continue
                    findings.append(
                        Citation(
                            document_id=document.id,
                            document_title=document.title,
                            document_version=document.updated_at.isoformat(),
                            document_index=index,
                            evidence_id=f"D{index}-{len(findings) + 1}",
                            chunk_id=c.id,
                            page_number=c.page_number,
                            bbox=c.bbox,
                            locator=c.locator,
                            text=c.text,
                            score=c.score,
                        )
                    )
            hits = current.chunks if current.paper else current.findings[document.id]
            count = len(hits) - len(existing)
            if retry:
                remaining = [d for d in dims if not any(covered(c.text, d) for c in hits)]
                yield current.event(
                    "evidence_collected",
                    **meta,
                    additional=count,
                    missing={call.document: remaining},
                )
            yield StepResult(
                "检索失败" if failed else f"新增 {count} 个证据片段",
                {"count": count, "document_id": str(document.id), "dimensions": dims},
                not failed,
            )

        return Node(
            f"{label}:{call.document}",
            tool.description,
            execute,
            branch=None if retry else meta,
            dimensions=tuple(dims),
        )

    async def _read(
        self,
        state: AgentState,
        doc_id: UUID,
        provider: str | None,
        tool: SearchTool,
        call: SearchCall,
        retry: bool,
    ) -> list[TextChunk]:
        dims = call.dimensions
        terms = " ".join(DIMENSIONS[d].replace("|", " ") for d in dims)
        query = state.context.query
        overview = call.tool == "summarize_document" or (
            not dims and bool(OVERVIEW.search(query) or state.context.focus)
        )
        if retry:
            # A narrow second query avoids dominance by already well-covered dimensions.
            query = terms
        else:
            extra = self.searches["summarize_document"].cues if overview else tool.cues
            query = " ".join([query, state.memory_hint, call.keywords, terms, extra]).strip()
        req = state.request
        k = req.top_k or max(len(dims), {"fast": 3, "balanced": 5, "deep": 8}[req.reasoning_level])
        if retry:
            k = min(k, 3)
        plan = self.retrieval.plan(query, req.reasoning_level, k)
        chunks = await self.retrieval.repository.search_chunks(
            doc_id, plan.semantic_query, k, lexical_query=plan.lexical_query
        )
        if any(c.paper_id != doc_id for c in chunks):
            raise ValueError("Unexpected document in retrieval")
        if provider == "hash":
            matches = offline_evidence(query, chunks)
            if overview and not dims and not retry:
                # Prefer the user's subject over generic overview cues such as
                # "conclusion". Retain broad coverage for an unfocused comparison.
                subject = OVERVIEW.sub(" ", state.context.query)
                matches = offline_evidence(subject, chunks) or matches
            chunks = matches or (chunks[:2] if overview and not retry else [])
        else:
            chunks = [c for c in chunks if (c.score or 0) >= plan.min_score]
        if retry:
            chunks = [c for c in chunks if any(covered(c.text, d) for d in dims)]
        return diverse(chunks, dims, k)

    async def research_gaps(self, state: AgentState):
        groups = {}
        for doc in targets(state).values():
            hits = state.chunks if state.paper else state.findings[doc.id]
            for hit in hits:
                match = re.search(DIMENSIONS["局限"], hit.text, re.I)
                if not match:
                    continue
                nearby = hit.text[max(0, match.start() - 90) : match.end() + 170]
                for pattern, question in _GAP_PROBES:
                    if re.search(pattern, nearby, re.I):
                        key = hit.id if isinstance(hit, TextChunk) else hit.chunk_id
                        groups.setdefault(question, {}).setdefault(doc.id, key)
        ranked = sorted(groups.items(), key=lambda item: -len(item[1]))
        state.research_questions = [(q, list(refs.values())) for q, refs in ranked[:3]]
        yield StepResult(
            "已按局限性证据整理待验证问题", {"questions": len(state.research_questions)}
        )

    def supplement_nodes(self, state: AgentState):
        if len(state.supplements) > MAX_RETRIES:
            raise ValueError("Supplement budget exceeded")
        for label, dims in state.supplements.items():
            call = SearchCall(document=label, tool="search_document", dimensions=dims)
            yield self.search_node(state, call, retry=True)

    async def check_evidence(self, state: AgentState):
        missing = {}
        count = 0
        for label, doc in targets(state).items():
            if doc.id in state.unavailable:
                continue
            hits = state.chunks if state.paper else state.findings[doc.id]
            count += len(hits)
            gaps = [d for d in state.dimensions if not any(covered(c.text, d) for c in hits)]
            if gaps:
                missing[label] = gaps
        if state.request.reasoning_level != "fast":
            for label in sorted(missing, key=lambda d: -len(missing[d]))[:MAX_RETRIES]:
                state.supplements[label] = missing[label]
        yield state.event("evidence_collected", count=count, missing=missing)
        yield StepResult(
            "已检查各文档的证据覆盖",
            {"count": count, "missing": missing},
            insert_after=tuple(self.supplement_nodes(state)),
        )
