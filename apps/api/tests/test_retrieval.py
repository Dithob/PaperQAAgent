from uuid import UUID

from app.models.schemas import PaperSearchResult, TextChunk
from app.services.embedding import stable_embedding
from app.services.retrieval import RetrievalService
from app.services.storage import InMemoryPaperRepository, make_chunk

QUESTION = "Does the method improve retrieval precision?"


class RecordingRepository(InMemoryPaperRepository):
    """Captures how the retrieval service drives the repository."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.calls: list[tuple[str, str | None]] = []

    async def search_chunks(
        self,
        paper_id: UUID,
        query: str,
        limit: int,
        *,
        lexical_query: str | None = None,
    ) -> list[TextChunk]:
        self.calls.append((query, lexical_query))
        return await super().search_chunks(
            paper_id, query, limit, lexical_query=lexical_query
        )


async def _paper_with_chunk(repository: InMemoryPaperRepository):
    paper = await repository.upsert_paper_from_result(PaperSearchResult(title="Retrieval"))
    chunk = make_chunk(
        paper.id,
        2,
        "Results",
        None,
        "The method improves retrieval precision on every benchmark.",
    )
    await repository.replace_pages_and_chunks(
        paper.id,
        [],
        [chunk],
        {chunk.id: stable_embedding(chunk.text, 128)},
    )
    return paper, chunk


def test_plan_keeps_the_semantic_query_unexpanded() -> None:
    service = RetrievalService(repository=InMemoryPaperRepository(128))

    fast = service.plan(QUESTION, "fast")
    balanced = service.plan(QUESTION, "balanced")
    deep = service.plan(QUESTION, "deep")

    # The embedding query is the raw question at every level; only the lexical
    # query grows, otherwise the appended terms would dilute the vector match.
    assert fast.semantic_query == balanced.semantic_query == deep.semantic_query == QUESTION
    assert fast.lexical_query == QUESTION
    assert "limitation" in balanced.lexical_query
    assert "ablation" in deep.lexical_query
    assert (fast.top_k, balanced.top_k, deep.top_k) == (5, 8, 12)


async def test_retrieve_sends_expanded_query_only_as_the_lexical_term() -> None:
    repository = RecordingRepository(embedding_dimensions=128)
    paper, chunk = await _paper_with_chunk(repository)

    chunks = await RetrievalService(repository).retrieve(paper.id, QUESTION, "balanced")

    assert repository.calls == [(QUESTION, f"{QUESTION} method results evidence conclusion limitation")]
    assert [item.id for item in chunks] == [chunk.id]


async def test_explicit_top_k_overrides_the_level_default() -> None:
    repository = RecordingRepository(embedding_dimensions=128)
    paper, _ = await _paper_with_chunk(repository)

    plan = RetrievalService(repository).plan(QUESTION, "fast", top_k=11)

    assert plan.top_k == 11


class FixedScoreRepository(InMemoryPaperRepository):
    """Returns two chunks with known scores so the threshold is deterministic."""

    async def search_chunks(
        self,
        paper_id: UUID,
        query: str,
        limit: int,
        *,
        lexical_query: str | None = None,
    ) -> list[TextChunk]:
        weak = make_chunk(paper_id, 1, None, None, "weak match")
        strong = make_chunk(paper_id, 2, None, None, "strong match")
        return [
            weak.model_copy(update={"score": 0.001}),
            strong.model_copy(update={"score": 0.5}),
        ]


async def test_retrieve_drops_chunks_below_min_score() -> None:
    repository = FixedScoreRepository(embedding_dimensions=128)
    paper = await repository.upsert_paper_from_result(PaperSearchResult(title="Scores"))

    chunks = await RetrievalService(repository).retrieve(paper.id, QUESTION, "balanced")

    # balanced uses min_score=0.02, so only the strong chunk survives.
    assert [chunk.score for chunk in chunks] == [0.5]


async def test_offline_filter_excludes_stop_words_and_planner_terms() -> None:
    from app.services.retrieval import offline_evidence

    _, chunk = await _paper_with_chunk(InMemoryPaperRepository(128))
    assert offline_evidence("What is the population of Mars?", [chunk]) == []
    assert offline_evidence("Retrieval precision?", [chunk]) == [chunk]
