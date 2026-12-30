from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import repository_dep
from app.models.schemas import (
    AgentMessage,
    AgentSession,
    PaperDetail,
    ProjectCreate,
    ProjectDocument,
    ProjectDocuments,
    ResearchProject,
)
from app.services.storage import PaperRepository

router = APIRouter(tags=["projects"])


@router.get("/papers")
async def library(repo: PaperRepository = Depends(repository_dep)) -> list[ProjectDocument]:
    return await repo.list_documents()


@router.get("/projects")
async def projects(repo: PaperRepository = Depends(repository_dep)) -> list[ResearchProject]:
    return await repo.list_projects()


@router.post("/projects", status_code=201)
async def create_project(
    data: ProjectCreate, repo: PaperRepository = Depends(repository_dep)
) -> ResearchProject:
    return await repo.create_project(data.name.strip())


async def project_repo(
    project_id: UUID, repo: PaperRepository = Depends(repository_dep)
) -> PaperRepository:
    if not any(p.id == project_id for p in await repo.list_projects()):
        raise HTTPException(404, "Project not found.")
    return repo


@router.get("/projects/{project_id}/documents")
async def documents(
    project_id: UUID, repo: PaperRepository = Depends(project_repo)
) -> list[ProjectDocument]:
    return await repo.list_documents(project_id)


@router.post("/projects/{project_id}/documents")
async def add_documents(
    project_id: UUID, data: ProjectDocuments, repo: PaperRepository = Depends(project_repo)
) -> list[ProjectDocument]:
    try:
        await repo.add_project_documents(project_id, data.document_ids)
    except KeyError as exc:
        raise HTTPException(404, "Document not found.") from exc
    return await repo.list_documents(project_id)


@router.get("/projects/{project_id}/documents/{document_id}")
async def open_source(
    project_id: UUID,
    document_id: UUID,
    chunk_id: UUID | None = None,
    repo: PaperRepository = Depends(project_repo),
) -> PaperDetail:
    if not any(d.id == document_id for d in await repo.list_documents(project_id)):
        raise HTTPException(404, "Source unavailable.")
    paper = await repo.get_paper(document_id)
    if not paper or (chunk_id and not await repo.get_chunk(document_id, chunk_id)):
        raise HTTPException(410, "Citation expired.")
    return paper


@router.get("/projects/{project_id}/sessions")
async def sessions(
    project_id: UUID, repo: PaperRepository = Depends(project_repo)
) -> list[AgentSession]:
    return await repo.list_project_sessions(project_id)


@router.get("/projects/{project_id}/sessions/{session_id}/messages")
async def messages(
    project_id: UUID, session_id: UUID, repo: PaperRepository = Depends(project_repo)
) -> list[AgentMessage]:
    session = await repo.get_qa_session(session_id)
    if not session or session.project_id != project_id:
        raise HTTPException(404, "Session not found.")
    return await repo.list_qa_messages(session_id)
