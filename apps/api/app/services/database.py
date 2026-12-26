import logging

from app.core.config import Settings
from app.services.embedding import EmbeddingProvider, create_embedding_provider
from app.services.postgres_storage import PostgresPaperRepository
from app.services.storage import InMemoryPaperRepository, PaperRepository

logger = logging.getLogger(__name__)

_memory_repository: InMemoryPaperRepository | None = None
_postgres_repository: PostgresPaperRepository | None = None
_memory_embedding_provider: EmbeddingProvider | None = None
_memory_embedding_provider_resolved = False


def get_repository(settings: Settings) -> PaperRepository:
    global _memory_repository, _postgres_repository
    if settings.storage_backend == "postgres":
        if _postgres_repository is None:
            _postgres_repository = PostgresPaperRepository(settings.database_url)
        return _postgres_repository
    if _memory_repository is None:
        _memory_repository = InMemoryPaperRepository(
            settings.embedding_dimensions,
            embedding_provider=_resolve_memory_embedding_provider(settings),
        )
    return _memory_repository


def _resolve_memory_embedding_provider(settings: Settings) -> EmbeddingProvider | None:
    """Build the query embedding provider for the in-memory repository.

    Retrieval only stays meaningful when the query is embedded by the same
    provider that indexed the chunks. When the provider cannot be constructed
    (for example a missing ``EMBEDDING_API_KEY``) the repository falls back to
    the deterministic local hash embedding instead of failing at startup; the
    warning tells the operator that remote indexing and local querying do not
    match.
    """
    global _memory_embedding_provider, _memory_embedding_provider_resolved
    if _memory_embedding_provider_resolved:
        return _memory_embedding_provider

    _memory_embedding_provider_resolved = True
    try:
        provider = create_embedding_provider(settings)
    except ValueError as exc:
        logger.warning(
            "In-memory retrieval falls back to local hash embeddings: %s "
            "Query vectors will not match chunks indexed by %r.",
            exc,
            settings.embedding_provider,
        )
        return None

    if provider.dimensions != settings.embedding_dimensions:
        logger.error(
            "Embedding dimension mismatch: provider %r returns %s dimensions but "
            "EMBEDDING_DIMENSIONS=%s.",
            provider.model,
            provider.dimensions,
            settings.embedding_dimensions,
        )
    _memory_embedding_provider = provider
    return _memory_embedding_provider


def reset_repository_cache() -> None:
    """Drop cached repositories and providers (used by tests)."""
    global _memory_repository, _postgres_repository
    global _memory_embedding_provider, _memory_embedding_provider_resolved
    _memory_repository = None
    _postgres_repository = None
    _memory_embedding_provider = None
    _memory_embedding_provider_resolved = False
