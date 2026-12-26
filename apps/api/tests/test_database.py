from app.core.config import Settings
from app.services.database import get_repository, reset_repository_cache
from app.services.embedding import HashEmbeddingProvider
from app.services.storage import InMemoryPaperRepository


def test_memory_repository_uses_configured_embedding_provider() -> None:
    reset_repository_cache()

    repository = get_repository(
        Settings(_env_file=None, embedding_provider="hash", embedding_dimensions=64)
    )

    assert isinstance(repository, InMemoryPaperRepository)
    assert isinstance(repository.embedding_provider, HashEmbeddingProvider)


def test_memory_repository_degrades_without_embedding_credentials() -> None:
    """A missing key must not break startup, but retrieval must not silently lie.

    The repository falls back to the local hash query embedding with a warning;
    chunks indexed by a remote provider are then only reachable lexically.
    """
    reset_repository_cache()

    repository = get_repository(
        Settings(
            _env_file=None,
            embedding_provider="openai",
            embedding_api_key=None,
            openai_api_key=None,
            embedding_dimensions=64,
        )
    )

    assert isinstance(repository, InMemoryPaperRepository)
    assert repository.embedding_provider is None


def test_repository_cache_is_reused_between_calls() -> None:
    reset_repository_cache()
    settings = Settings(_env_file=None, embedding_provider="hash", embedding_dimensions=64)

    assert get_repository(settings) is get_repository(settings)
