from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response

from app.agent.memory import edit, save
from app.api.deps import repository_dep
from app.models.schemas import MemoryCreate, MemoryItem, MemoryScope, MemoryUpdate
from app.services.storage import PaperRepository

router = APIRouter(prefix="/memories", tags=["memories"])


async def validate_scope(scope: MemoryScope, repo: PaperRepository):
    if scope.project_id and not any(p.id == scope.project_id for p in await repo.list_projects()):
        raise HTTPException(404, "Project not found.")
    if scope.paper_id and not await repo.get_paper(scope.paper_id):
        raise HTTPException(404, "Paper not found.")


async def memory_scope(
    project_id: UUID | None = None,
    paper_id: UUID | None = None,
    repo: PaperRepository = Depends(repository_dep),
) -> MemoryScope:
    if project_id and paper_id:
        raise HTTPException(422, "Specify only one memory scope.")
    scope = MemoryScope(project_id=project_id, paper_id=paper_id)
    await validate_scope(scope, repo)
    return scope


@router.get("")
async def list_memories(
    scope: MemoryScope = Depends(memory_scope), repo: PaperRepository = Depends(repository_dep)
) -> list[MemoryItem]:
    return await repo.memories.list(scope)


@router.post("", status_code=201)
async def create_memory(
    data: MemoryCreate, repo: PaperRepository = Depends(repository_dep)
) -> MemoryItem:
    scope = MemoryScope(project_id=data.project_id, paper_id=data.paper_id)
    await validate_scope(scope, repo)
    documents, evidence = [], []
    if data.source_session_id or data.source_message_id:
        session = (
            await repo.get_qa_session(data.source_session_id) if data.source_session_id else None
        )
        if (
            not session
            or session.project_id != scope.project_id
            or session.paper_id != scope.paper_id
        ):
            raise HTTPException(404, "Source not found.")
        message = next(
            (m for m in await repo.list_qa_messages(session.id) if m.id == data.source_message_id),
            None,
        )
        if not message:
            raise HTTPException(404, "Source not found.")
        documents = list(dict.fromkeys(c.document_id for c in message.citations if c.document_id))
        if not documents and message.paper_id:
            documents = [message.paper_id]
        evidence = [c.chunk_id for c in message.citations]
    try:
        return await save(repo, data, documents=documents, evidence=evidence)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.patch("/{memory_id}")
async def update_memory(
    memory_id: UUID,
    data: MemoryUpdate,
    scope: MemoryScope = Depends(memory_scope),
    repo: PaperRepository = Depends(repository_dep),
) -> MemoryItem:
    try:
        return await edit(repo, scope, memory_id, data)
    except KeyError as exc:
        raise HTTPException(404, "Memory not found.") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.delete("/{memory_id}", status_code=204)
async def delete_memory(
    memory_id: UUID,
    scope: MemoryScope = Depends(memory_scope),
    repo: PaperRepository = Depends(repository_dep),
) -> Response:
    try:
        await edit(repo, scope, memory_id, None)
    except KeyError as exc:
        raise HTTPException(404, "Memory not found.") from exc
    return Response(status_code=204)
