from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from app.models.schemas import ReasoningLevel, TextChunk
from app.services.embedding import tokenize
from app.services.storage import PaperRepository


@dataclass(frozen=True)
class RetrievalPlan:
    """How one question is turned into a search request.

    The semantic and lexical queries are kept apart on purpose. Deep reasoning
    levels expand the question with domain terms, and appending those terms to
    the embedding query dilutes the vector match, while scoring them lexically
    against the same string lowers every chunk's keyword score (the score is
    ``matched_query_tokens / query_tokens``). The embedding therefore always
    sees the original question, and only the lexical term is expanded.
    """

    semantic_query: str
    lexical_query: str
    top_k: int
    min_score: float


class RetrievalService:
    def __init__(self, repository: PaperRepository) -> None:
        self.repository = repository

    async def retrieve(
        self,
        paper_id: UUID,
        question: str,
        reasoning_level: ReasoningLevel,
        top_k: int | None = None,
    ) -> list[TextChunk]:
        return await self.retrieve_plan(paper_id, self.plan(question, reasoning_level, top_k))

    async def retrieve_plan(self, paper_id: UUID, plan: RetrievalPlan) -> list[TextChunk]:
        chunks = await self.repository.search_chunks(
            paper_id,
            plan.semantic_query,
            plan.top_k,
            lexical_query=plan.lexical_query,
        )
        return [chunk for chunk in chunks if (chunk.score or 0) >= plan.min_score]

    def plan(
        self,
        question: str,
        reasoning_level: ReasoningLevel,
        top_k: int | None = None,
    ) -> RetrievalPlan:
        default_top_k = {"fast": 5, "balanced": 8, "deep": 12}[reasoning_level]
        min_score = {"fast": 0.015, "balanced": 0.02, "deep": 0.02}[reasoning_level]
        semantic_query = " ".join(question.split())
        return RetrievalPlan(
            semantic_query=semantic_query,
            lexical_query=self._lexical_query_for_level(semantic_query, reasoning_level),
            top_k=top_k or default_top_k,
            min_score=min_score,
        )

    @staticmethod
    def _lexical_query_for_level(question: str, reasoning_level: ReasoningLevel) -> str:
        if reasoning_level == "fast":
            return question
        if reasoning_level == "balanced":
            return f"{question} method results evidence conclusion limitation"
        return (
            f"{question} abstract introduction method methodology experiment results analysis "
            "ablation limitation conclusion evidence"
        )


_STOP_WORDS = frozenset(
    "a an and are as at be by do does did for from had has have how in is it many of on or "
    "that the this to was were what when where which who why with".split()
)


def offline_evidence(question: str, chunks: list[TextChunk]) -> list[TextChunk]:
    """Discard hits based solely on stop words, hash collisions or expanded terms."""
    terms = set(tokenize(question)) - _STOP_WORDS
    return [c for c in chunks if terms.intersection(tokenize(c.text))]
