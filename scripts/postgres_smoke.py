"""Exercise two disposable databases. Never target a working database."""
import asyncio
import os
import sys
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps/api"))
from app.core.config import Settings
from app.models.schemas import AgentChatRequest, PaperSearchResult, MemoryCreate, MemoryScope, MemoryUpdate
from app.agent import memory
from app.services.document_service import DocumentService
from app.services.migrations import run_migrations
from app.services.paper_agent import PaperChatAgent
from app.services.run_manager import RunManager
from app.services.pdf_service import PdfService
from app.services.postgres_storage import PostgresPaperRepository


async def verify(db, legacy, url=None):
    url = url or "postgresql://qaagent:qaagent@127.0.0.1:5432/" + db
    settings = Settings(_env_file=None, storage_backend="postgres", database_url=url,
                        embedding_provider="hash", llm_api_key=None, openai_api_key=None)
    async with await psycopg.AsyncConnection.connect(url, autocommit=True) as conn:
        if (await (await conn.execute("SELECT to_regclass('papers')")).fetchone())[0] is not None:
            raise RuntimeError("Refusing to touch an existing schema")
        schema = (ROOT / "infra/init.sql").read_text(encoding="utf8")
        if legacy:
            # Reconstruct the pre-project layout. Migration 004 must do the upgrade.
            schema = schema[:schema.index("CREATE TABLE IF NOT EXISTS projects (")] + schema[schema.index("CREATE TABLE IF NOT EXISTS schema_migrations"):]
        await conn.execute(schema)
        if legacy:
            await conn.execute("DELETE FROM schema_migrations")
            await conn.execute("ALTER TABLE papers DROP COLUMN doc_format")
            await conn.execute("ALTER TABLE text_chunks DROP COLUMN locator")
            await conn.execute("ALTER TABLE pdf_assets DROP COLUMN mime_type")
            await conn.execute("INSERT INTO papers(id,title,parse_status) VALUES(gen_random_uuid(),'Legacy','ready')")
    await run_migrations(settings)
    await run_migrations(settings)
    async with await psycopg.AsyncConnection.connect(url) as conn:
        assert (await (await conn.execute("SELECT count(*) FROM schema_migrations")).fetchone())[0] == 6
        if legacy:
            assert (await (await conn.execute("SELECT parse_status FROM papers")).fetchone())[0] == "queued"
    async def open_repository():
        repo = PostgresPaperRepository(url)
        if db in ("fresh", "legacy"):
            # The PGlite socket adapter multiplexes clients on a single backend.
            # Per-connection psycopg statement names would collide across clients.
            repo.pool.kwargs["prepare_threshold"] = None
        await repo.open()
        return repo

    repo = await open_repository()
    try:
        paper = await repo.upsert_paper_from_result(PaperSearchResult(title="Fixture"))
        await PdfService(settings, repo).parse_and_index(paper.id, ROOT / "examples/papers/field-study.pdf")
        response = [e async for e in PaperChatAgent(settings, repo).stream(
            AgentChatRequest(paper_id=paper.id, message="Retrieval precision?", reasoning_level="fast")
        )]
        assert response[-1].event == "final", response[-1].payload
        assert "87 percent" in response[-1].payload["answer"]
        document = await repo.create_uploaded_paper(
            title="Notes", authors=[], year=None, venue=None, abstract=None,
            doi=None, pdf_url=None, doc_format="markdown",
        )
        source = ROOT / "examples/papers/experiment-notes.md"
        await repo.set_pdf_asset(document.id, str(source), source.name, None, source.stat().st_size, "text/markdown")
        await DocumentService(settings, repo).parse_and_index(document.id, source)
        notes = [e async for e in PaperChatAgent(settings, repo).stream(
            AgentChatRequest(paper_id=document.id, message="Unverified claims?", reasoning_level="fast")
        )]
        project = await repo.create_project("Test project")
        await repo.add_project_documents(project.id, [paper.id, document.id])
        async def hold_verification(state):
            await asyncio.Event().wait()
            yield

        agent = PaperChatAgent(settings, repo)
        agent.multi.verify = hold_verification
        manager = RunManager()
        job = manager.start(agent, AgentChatRequest(
            project_id=project.id, message="Compare retrieval precision and claims",
            scope={"mode":"selected_documents","document_ids":[paper.id,document.id]},
        ))
        async with asyncio.timeout(15):
            async for event in job.listen():
                if event.event == "tool_finished" and event.payload["name"] == "compare_documents":
                    break
                assert event.event != "error", event.payload
        await manager.shutdown()
        await repo.close()
        key = job.journal.record.run_id
        if db in ("fresh", "legacy"):
            # New interpreter, empty process globals. Only the disposable database survives.
            import subprocess
            await asyncio.to_thread(
                subprocess.run, [sys.executable, __file__, "restart", str(key)], timeout=30, check=True
            )
        else:
            await restart(settings, key)
        repo = await open_repository()
        compared = (await repo.checkpoints.get(key)).events
        assert any(e.event == "run_resumed" for e in compared), compared[-1].payload
        assert not await repo.checkpoints.running()
        assert compared[-1].event == "final", compared[-1].payload
        assert len({c["document_id"] for c in compared[-1].payload["citations"]}) == 2
        async with await psycopg.AsyncConnection.connect(url) as conn:
            rows = await (await conn.execute(
                "SELECT name FROM agent_run_steps WHERE run_id=%s", (compared[-1].run_id,)
            )).fetchall()
        assert sorted(row[0] for row in rows) == sorted(
            event.payload["name"] for event in compared if event.event == "tool_finished"
        )
        scope = MemoryScope(project_id=project.id)
        old = await memory.save(repo, MemoryCreate(project_id=project.id, category="research_direction", content="QA"))
        new = await memory.save(repo, MemoryCreate(project_id=project.id, category="research_direction", content="RAG"))
        await memory.save(repo, MemoryCreate(paper_id=paper.id, category="research_history", content="Read paper"))
        assert notes[-1].event == "final" and "[L7-10]" in notes[-1].payload["answer"]
    finally:
        await repo.close()
    repo = await open_repository()
    try:
        items = await repo.memories.list(scope)
        assert len(items) == 3, items
        assert next(m for m in items if m.id == old.id).status == "superseded"
        topic = next(m for m in items if m.category == "research_history")
        assert len(topic.source_document_ids) == 2 and topic.evidence_ids
        assert not await repo.memories.list(MemoryScope())
        await memory.edit(repo, scope, new.id, MemoryUpdate(content="Long context"))
        await memory.edit(repo, scope, old.id, None)
        assert {m.content for m in await repo.memories.list(scope)} == {"Long context", topic.content}
        saved = await repo.get_paper(document.id)
        assert saved.doc_format == "markdown" and saved.pdf_asset.mime_type == "text/markdown"
        messages = await repo.list_qa_messages(notes[-1].session_id)
        assert messages[-1].citations[0].locator.label == "L7-10"
        assert (await repo.get_paper(paper.id)).chunks_count == 6
        assert len(await repo.list_qa_messages(response[-1].session_id)) == 2
        session = (await repo.list_project_sessions(project.id))[0]
        assert session.document_ids == [paper.id, document.id]
        assert (await repo.list_qa_messages(session.id))[-1].target_ids == session.document_ids
        await repo.delete_paper(paper.id)
        assert not await repo.memories.list(MemoryScope(paper_id=paper.id))
        assert len(await repo.list_qa_messages(session.id)) == 2
        assert len(await repo.list_documents(project.id)) == 1
    finally:
        await repo.close()
    print(db, "migration, indexing, search and persistence passed")


async def restart(settings, key):
    from app import main
    from app.agent.multi_document import MultiDocumentWorkflow

    async def forbidden(*args, **kwargs):
        raise AssertionError("Repeated completed research")

    repo = PostgresPaperRepository(settings.database_url)
    repo.pool.kwargs["prepare_threshold"] = None
    async with await psycopg.AsyncConnection.connect(settings.database_url) as conn:
        row = await (await conn.execute(
            "SELECT status, data FROM agent_checkpoints WHERE run_id=%s", (key,)
        )).fetchone()
        assert row[0] == "running" and "compare_documents" in row[1]["completed"]

    from unittest.mock import patch
    with (
        patch.object(main, "get_settings", return_value=settings),
        patch.object(main, "get_repository", return_value=repo),
        patch.object(MultiDocumentWorkflow, "synthesize", forbidden),
        patch.object(repo, "search_chunks", forbidden),
    ):
        app = main.create_app()
        async with asyncio.timeout(15), app.router.lifespan_context(app):
            record = await repo.checkpoints.get(key)
            agent = PaperChatAgent(settings, repo)
            events = [e async for e in app.state.runs.subscribe(agent, record, 0)]
            assert events[-1].event == "final", events[-1].payload


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    if sys.argv[1:2] == ["restart"]:
        from uuid import UUID
        settings = Settings(
            _env_file=None, storage_backend="postgres",
            database_url="postgresql://postgres@127.0.0.1:55479/postgres?sslmode=disable",
            embedding_provider="hash", llm_api_key=None, openai_api_key=None,
            paper_storage_dir=".tmp/demo-pdfs",
        )
        asyncio.run(restart(settings, UUID(sys.argv[2])))
    elif sys.argv[1:] in (["fresh"], ["legacy"]):
        mode = sys.argv[1]
        url = "postgresql://postgres@127.0.0.1:55479/postgres?sslmode=disable"
        asyncio.run(verify(mode, mode == "legacy", url))
    elif os.environ.get("GITHUB_ACTIONS") == "true":
        asyncio.run(verify("paperqa_fresh", False))
        asyncio.run(verify("paperqa_upgrade", True))
    else:
        raise SystemExit("Use the disposable PGlite runner or GitHub Actions")
