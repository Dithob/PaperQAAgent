import math
from collections.abc import Awaitable, Callable

from app.models.schemas import PaperSearchResult
from app.services.embedding import stable_embedding
from app.services.storage import InMemoryPaperRepository, make_chunk

RELEVANT_TEXT = "The method retrieves graph neighborhoods before generating grounded answers."
DISTRACTOR_TEXT = "The appendix lists unrelated hyperparameters for image augmentation."
QUERY = "graph grounded retrieval"


class RecordingEmbeddingProvider:
    """Stands in for a remote provider such as DashScope or OpenAI.

    Its vectors are deterministic but deliberately live in a different space
    than ``stable_embedding``, which is what makes the provider-injection
    regression detectable.
    """

    model = "recording-test"
    version = "test"

    def __init__(self, dimensions: int = 128) -> None:
        self.dimensions = dimensions
        self.queries: list[str] = []

    async def embed_documents(self, texts) -> list[list[float]]:
        return [self._vector(text) for text in texts]

    async def embed_query(self, text: str) -> list[float]:
        self.queries.append(text)
        return self._vector(text)

    def _vector(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        for token in text.lower().split():
            vector[sum(ord(char) for char in token) % self.dimensions] += 1.0
        norm = math.sqrt(sum(value * value for value in vector)) or 1.0
        return [value / norm for value in vector]


async def _hash_vectors(texts: list[str]) -> list[list[float]]:
    return [stable_embedding(text, 128) for text in texts]


async def _indexed_paper(
    repository: InMemoryPaperRepository,
    embed: Callable[[list[str]], Awaitable[list[list[float]]]],
):
    paper = await repository.upsert_paper_from_result(PaperSearchResult(title="Graph RAG"))
    relevant = make_chunk(paper.id, 2, "Method", None, RELEVANT_TEXT)
    distractor = make_chunk(paper.id, 5, "Appendix", None, DISTRACTOR_TEXT)
    vectors = await embed([RELEVANT_TEXT, DISTRACTOR_TEXT])
    await repository.replace_pages_and_chunks(
        paper.id,
        [],
        [distractor, relevant],
        dict(zip((relevant.id, distractor.id), vectors, strict=True)),
    )
    return paper, relevant, distractor


async def test_search_chunks_combines_vector_and_keyword_scores() -> None:
    """No provider configured: the deterministic hash space stays consistent."""
    repository = InMemoryPaperRepository(embedding_dimensions=128)
    paper, relevant, _ = await _indexed_paper(repository, _hash_vectors)

    chunks = await repository.search_chunks(paper.id, QUERY, 2)

    assert chunks[0].id == relevant.id
    assert chunks[0].score is not None


async def test_search_chunks_uses_injected_embedding_provider() -> None:
    """The query must be embedded by the provider that indexed the chunks.

    Regression: the in-memory repository used to embed every query with the
    local hash function, so with a real provider configured the cosine term
    compared two unrelated vector spaces and retrieval silently degraded to
    keyword-only scoring.
    """
    provider = RecordingEmbeddingProvider(128)
    repository = InMemoryPaperRepository(embedding_dimensions=128, embedding_provider=provider)
    paper, relevant, distractor = await _indexed_paper(repository, provider.embed_documents)

    chunks = await repository.search_chunks(paper.id, QUERY, 2)

    assert provider.queries == [QUERY]
    assert chunks[0].id == relevant.id
    assert chunks[0].id != distractor.id

    # A/B proof that the provider path actually reaches the stored vectors: the
    # same chunks scored against a locally hashed query vector are much weaker.
    hashed = InMemoryPaperRepository(embedding_dimensions=128)
    hashed_paper, _, _ = await _indexed_paper(hashed, provider.embed_documents)
    hashed_chunks = await hashed.search_chunks(hashed_paper.id, QUERY, 2)

    assert chunks[0].score is not None
    assert hashed_chunks[0].score is not None
    assert chunks[0].score > 0.4
    assert hashed_chunks[0].score < 0.25
    # Under the hash query vector the relevant chunk is not even ranked first,
    # which is exactly the silent degradation this regression test pins down.
    assert hashed_chunks[0].id != relevant.id
