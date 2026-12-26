"""Exercise two disposable databases. Never target a working database."""
import asyncio
import os
import sys
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps/api"))
from app.core.config import Settings
from app.models.schemas import AgentChatRequest, PaperSearchResult
from app.services.migrations import run_migrations
from app.services.paper_agent import PaperChatAgent
from app.services.pdf_service import PdfService
from app.services.postgres_storage import PostgresPaperRepository


async def verify(db, legacy, url=None):
    url = url or "postgresql://qaagent:qaagent@127.0.0.1:5432/" + db
    settings = Settings(_env_file=None, storage_backend="postgres", database_url=url,
                        embedding_provider="hash", llm_api_key=None, openai_api_key=None)
    async with await psycopg.AsyncConnection.connect(url, autocommit=True) as conn:
        if (await (await conn.execute("SELECT to_regclass('papers')")).fetchone())[0] is not None:
            raise RuntimeError("Refusing to touch an existing schema")
        await conn.execute((ROOT / "infra/init.sql").read_text(encoding="utf8"))
        if legacy:
            await conn.execute("DELETE FROM schema_migrations")
            await conn.execute("INSERT INTO papers(id,title,parse_status) VALUES(gen_random_uuid(),'Legacy','ready')")
    await run_migrations(settings)
    await run_migrations(settings)
    async with await psycopg.AsyncConnection.connect(url) as conn:
        assert (await (await conn.execute("SELECT count(*) FROM schema_migrations")).fetchone())[0] == 2
        if legacy:
            assert (await (await conn.execute("SELECT parse_status FROM papers")).fetchone())[0] == "queued"
    repo = PostgresPaperRepository(url)
    await repo.open()
    try:
        paper = await repo.upsert_paper_from_result(PaperSearchResult(title="Fixture"))
        await PdfService(settings, repo).parse_and_index(paper.id, ROOT / "examples/papers/field-study.pdf")
        response = [e async for e in PaperChatAgent(settings, repo).stream(
            AgentChatRequest(paper_id=paper.id, message="Retrieval precision?", reasoning_level="fast")
        )]
        assert response[-1].event == "final", response[-1].payload
        assert "87 percent" in response[-1].payload["answer"]
    finally:
        await repo.close()
    repo = PostgresPaperRepository(url)
    await repo.open()
    try:
        assert (await repo.get_paper(paper.id)).chunks_count == 6
        assert len(await repo.list_qa_messages(response[-1].session_id)) == 2
    finally:
        await repo.close()
    print(db, "migration, indexing, search and persistence passed")


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    if sys.argv[1:] in (["fresh"], ["legacy"]):
        mode = sys.argv[1]
        url = "postgresql://postgres@127.0.0.1:55479/postgres?sslmode=disable"
        asyncio.run(verify(mode, mode == "legacy", url))
    elif os.environ.get("GITHUB_ACTIONS") == "true":
        asyncio.run(verify("paperqa_fresh", False))
        asyncio.run(verify("paperqa_upgrade", True))
    else:
        raise SystemExit("Use the disposable PGlite runner or GitHub Actions")
