from __future__ import annotations

import argparse
import asyncio
from uuid import UUID

from app.core.config import get_settings
from app.services.database import get_repository
from app.services.document_service import DocumentService
from app.services.migrations import run_migrations
from app.services.postgres_storage import PostgresPaperRepository


async def reindex_paper(paper_id: UUID) -> None:
    settings = get_settings()
    if settings.storage_backend != "postgres":
        raise ValueError("Reindexing requires STORAGE_BACKEND=postgres.")
    await run_migrations(settings)
    repository = get_repository(settings)
    if not isinstance(repository, PostgresPaperRepository):
        raise RuntimeError("PostgreSQL repository was not initialized.")
    await repository.open()
    try:
        paper = await repository.get_paper(paper_id)
        if not paper or not paper.pdf_path:
            raise ValueError("Document asset was not found.")
        await DocumentService(settings, repository).parse_and_index(
            paper_id, paper.pdf_path, paper.doc_format
        )
    finally:
        await repository.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Rebuild one paper's pages, chunks, and embeddings.")
    parser.add_argument("paper_id", type=UUID)
    args = parser.parse_args()
    asyncio.run(reindex_paper(args.paper_id))


if __name__ == "__main__":
    main()
