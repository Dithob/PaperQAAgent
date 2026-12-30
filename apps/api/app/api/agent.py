from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from app.api.deps import paper_chat_agent_dep, repository_dep
from app.models.schemas import (
    AgentChatEvent,
    AgentChatRequest,
    AgentMessage,
    AgentSession,
    LLMConfig,
    RunSummary,
)
from app.services.checkpoints import ConcurrentWrite, RunRecord
from app.services.paper_agent import PaperChatAgent
from app.services.storage import PaperRepository

router = APIRouter(prefix="/agent", tags=["agent"])


@router.post(
    "/chat/stream",
    response_class=StreamingResponse,
    responses={
        200: {
            "description": "SSE events. Replace provisional token deltas with final.answer and final.citations in the payload.",
            "content": {"text/event-stream": {"schema": {"type": "string"}}},
        }
    },
)
async def stream_agent_chat(
    request: Request,
    payload: AgentChatRequest,
    agent: PaperChatAgent = Depends(paper_chat_agent_dep),
) -> StreamingResponse:
    job = request.app.state.runs.start(agent, payload)
    return event_response(job.listen())


def event_response(events):
    async def event_stream() -> AsyncIterator[str]:
        async for event in events:
            yield _sse(event)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-store", "X-Accel-Buffering": "no"},
    )


async def check_scope(repository, session_id, paper_id, project_id):
    if bool(paper_id) == bool(project_id):
        raise HTTPException(422, "Specify exactly one paper_id or project_id.")
    session = await repository.get_qa_session(session_id)
    if not session or session.paper_id != paper_id or session.project_id != project_id:
        raise HTTPException(404, "Session not found.")


async def scoped_run(
    run_id: UUID,
    session_id: UUID,
    paper_id: UUID | None = None,
    project_id: UUID | None = None,
    repository: PaperRepository = Depends(repository_dep),
) -> RunRecord:
    await check_scope(repository, session_id, paper_id, project_id)
    record = await repository.checkpoints.get(run_id)
    if not record or record.session_id != session_id:
        raise HTTPException(404, "Run not found.")
    return record


@router.get("/runs/latest")
async def latest_run(
    session_id: UUID,
    paper_id: UUID | None = None,
    project_id: UUID | None = None,
    repository: PaperRepository = Depends(repository_dep),
) -> RunSummary | None:
    await check_scope(repository, session_id, paper_id, project_id)
    record = await repository.checkpoints.latest(session_id)
    return record.summary() if record else None


@router.get("/runs/{run_id}/events", response_class=StreamingResponse)
async def subscribe_run(
    request: Request,
    after: int = Query(0, ge=0),
    last_event_id: int | None = Header(None, ge=0),
    record: RunRecord = Depends(scoped_run),
    agent: PaperChatAgent = Depends(paper_chat_agent_dep),
) -> StreamingResponse:
    cursor = max(after, last_event_id or 0)
    if cursor > len(record.events):
        raise HTTPException(409, "Invalid event cursor.")
    return event_response(request.app.state.runs.subscribe(agent, record, cursor))


@router.post("/runs/{run_id}/{action}")
async def control_run(
    request: Request,
    action: Literal["pause", "cancel", "resume"],
    config: LLMConfig | None = None,
    record: RunRecord = Depends(scoped_run),
    agent: PaperChatAgent = Depends(paper_chat_agent_dep),
) -> RunSummary:
    try:
        updated = await request.app.state.runs.control(agent, record, action, config)
    except ConcurrentWrite as exc:
        raise HTTPException(409, "Run is controlled by another worker.") from exc
    return updated.summary()


@router.get("/sessions", response_model=list[AgentSession])
async def list_agent_sessions(
    paper_id: UUID = Query(),
    repository: PaperRepository = Depends(repository_dep),
) -> list[AgentSession]:
    paper = await repository.get_paper(paper_id)
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found.")
    return await repository.list_qa_sessions(paper_id)


@router.get("/sessions/{session_id}/messages", response_model=list[AgentMessage])
async def list_agent_messages(
    session_id: UUID,
    paper_id: UUID = Query(),
    repository: PaperRepository = Depends(repository_dep),
) -> list[AgentMessage]:
    session = await repository.get_qa_session(session_id)
    if not session or session.paper_id != paper_id:
        raise HTTPException(status_code=404, detail="Session not found.")
    return await repository.list_qa_messages(session_id)


def _sse(event: AgentChatEvent) -> str:
    cursor = f"id: {event.sequence}\n" if event.sequence else ""
    return f"{cursor}event: {event.event}\ndata: {json.dumps(event.model_dump(mode='json'), ensure_ascii=False)}\n\n"
