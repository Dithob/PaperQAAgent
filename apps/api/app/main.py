from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.agent import router as agent_router
from app.api.llm import router as llm_router
from app.api.memories import router as memories_router
from app.api.papers import router as papers_router
from app.api.projects import router as projects_router
from app.api.settings import router as settings_router
from app.core.config import get_settings
from app.services.database import get_repository
from app.services.migrations import run_migrations
from app.services.paper_agent import PaperChatAgent
from app.services.postgres_storage import PostgresPaperRepository
from app.services.run_manager import RunManager


class PdfFiles(StaticFiles):
    """Keep the legacy PDF endpoint scoped to PDFs in shared storage."""

    async def get_response(self, path, scope):
        if not path.lower().endswith(".pdf"):
            raise HTTPException(404)
        return await super().get_response(path, scope)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    repository = None
    if settings.storage_backend == "postgres":
        await run_migrations(settings)
        repository = get_repository(settings)
        if isinstance(repository, PostgresPaperRepository):
            await repository.open()
    try:
        if repository:
            await app.state.runs.recover(PaperChatAgent(settings, repository))
        yield
    finally:
        await app.state.runs.shutdown()
        if isinstance(repository, PostgresPaperRepository):
            await repository.close()


def create_app() -> FastAPI:
    settings = get_settings()
    settings.storage_path.mkdir(parents=True, exist_ok=True)
    app = FastAPI(
        title="Purper API",
        version="2.0.0",
        description="Multi-format document reading, academic search, and native citation-grounded QA service.",
        lifespan=lifespan,
    )
    app.state.runs = RunManager()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.web_origin, "http://localhost:3000", "http://127.0.0.1:3000"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(settings_router, prefix="/api")
    app.include_router(llm_router, prefix="/api")
    app.include_router(agent_router, prefix="/api")
    app.include_router(memories_router, prefix="/api")
    app.include_router(projects_router, prefix="/api")
    app.include_router(papers_router, prefix="/api")
    if settings.public_pdf_files:
        app.mount("/files/pdfs", PdfFiles(directory=str(settings.storage_path)), name="pdfs")

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
