from __future__ import annotations

import re
from collections import defaultdict
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID, uuid4

from app.models.schemas import (
    AgentMessage,
    AgentRun,
    AgentRunStep,
    AgentSession,
    BoundingBox,
    ChunkLocator,
    DocumentFormat,
    Paper,
    PaperDetail,
    PaperSearchResult,
    PdfAsset,
    PdfPage,
    ProjectDocument,
    ResearchProject,
    SourceIds,
    TextChunk,
)
from app.services.checkpoints import Checkpoints, LocalCheckpoints
from app.services.embedding import (
    EmbeddingProvider,
    cosine_similarity,
    keyword_overlap,
    stable_embedding,
)
from app.services.memory_store import LocalMemories, MemoryStore


def utcnow() -> datetime:
    return datetime.now(UTC)


class PaperRepository(Protocol):
    memories: MemoryStore
    checkpoints: Checkpoints

    async def create_project(self, name: str) -> ResearchProject: ...

    async def list_projects(self) -> list[ResearchProject]: ...

    async def list_documents(self, project_id: UUID | None = None) -> list[ProjectDocument]: ...

    async def add_project_documents(self, project_id: UUID, ids: list[UUID]) -> None: ...

    async def list_project_sessions(self, project_id: UUID) -> list[AgentSession]: ...

    async def delete_paper(self, paper_id: UUID) -> None: ...

    async def upsert_paper_from_result(self, result: PaperSearchResult) -> Paper: ...

    async def create_uploaded_paper(
        self,
        title: str,
        authors: list[str],
        year: int | None,
        venue: str | None,
        abstract: str | None,
        doi: str | None,
        pdf_url: str | None,
        doc_format: DocumentFormat = "pdf",
    ) -> Paper: ...

    async def get_paper(self, paper_id: UUID) -> PaperDetail | None: ...

    async def set_pdf_asset(
        self,
        paper_id: UUID,
        storage_path: str,
        original_filename: str | None,
        sha256: str | None,
        byte_size: int | None,
        mime_type: str | None = None,
    ) -> PdfAsset: ...

    async def replace_pages_and_chunks(
        self,
        paper_id: UUID,
        pages: list[PdfPage],
        chunks: list[TextChunk],
        embeddings: dict[UUID, list[float]],
    ) -> None: ...

    async def set_parse_status(self, paper_id: UUID, status: str) -> None: ...

    async def set_embedding_metadata(
        self,
        paper_id: UUID,
        provider: str,
        model: str,
        dimensions: int,
        version: str,
    ) -> None: ...

    async def search_chunks(
        self,
        paper_id: UUID,
        query: str,
        limit: int,
        *,
        lexical_query: str | None = None,
    ) -> list[TextChunk]: ...

    async def get_chunk(self, paper_id: UUID, chunk_id: UUID) -> TextChunk | None: ...

    async def add_qa_message(
        self,
        paper_id: UUID | None,
        role: str,
        content: str,
        citations: list[dict],
        session_id: UUID | None = None,
        *, document_ids: list[UUID] | None = None, target_ids: list[UUID] | None = None,
        message_id: UUID | None = None,
    ) -> UUID: ...

    async def create_qa_session(self, paper_id: UUID | None, title: str | None = None, *, project_id: UUID | None = None, document_ids: list[UUID] | None = None) -> AgentSession: ...

    async def get_qa_session(self, session_id: UUID) -> AgentSession | None: ...

    async def list_qa_sessions(self, paper_id: UUID) -> list[AgentSession]: ...

    async def list_qa_messages(self, session_id: UUID) -> list[AgentMessage]: ...

    async def create_agent_run(
        self,
        session_id: UUID,
        paper_id: UUID | None,
        reasoning_level: str,
        strict_citations: bool,
        *, document_ids: list[UUID] | None = None, target_ids: list[UUID] | None = None,
    ) -> AgentRun: ...

    async def complete_agent_run(
        self,
        run_id: UUID,
        status: str,
        error: str | None = None,
    ) -> None: ...

    async def add_agent_run_step(
        self,
        run_id: UUID,
        name: str,
        status: str,
        detail: str | None,
        elapsed_ms: int | None = None,
        payload: dict | None = None,
    ) -> AgentRunStep: ...


class InMemoryPaperRepository:
    def __init__(
        self,
        embedding_dimensions: int = 384,
        embedding_provider: EmbeddingProvider | None = None,
    ) -> None:
        self.embedding_dimensions = embedding_dimensions
        # Query embeddings must come from the same provider that indexed the
        # chunks. Without a provider the repository keeps the deterministic
        # local hash embedding, which is only consistent with chunks that were
        # indexed by ``HashEmbeddingProvider`` (offline runs and tests).
        self.embedding_provider = embedding_provider
        self.papers: dict[UUID, Paper] = {}
        self.assets: dict[UUID, PdfAsset] = {}
        self.pages: dict[UUID, list[PdfPage]] = defaultdict(list)
        self.chunks: dict[UUID, list[TextChunk]] = defaultdict(list)
        self.embeddings: dict[UUID, list[float]] = {}
        self.projects: dict[UUID, ResearchProject] = {}
        self.members: dict[UUID, list[UUID]] = {}
        self.memories = LocalMemories()
        self.checkpoints = LocalCheckpoints(self)
        self.qa_messages: list[dict] = []
        self.qa_sessions: dict[UUID, AgentSession] = {}
        self.agent_runs: dict[UUID, AgentRun] = {}
        self.agent_run_steps: list[AgentRunStep] = []

    async def upsert_paper_from_result(self, result: PaperSearchResult) -> Paper:
        existing = self._find_existing(result)
        now = utcnow()
        if existing:
            updated = existing.model_copy(
                update={
                    "title": result.title or existing.title,
                    "authors": result.authors or existing.authors,
                    "year": result.year or existing.year,
                    "venue": result.venue or existing.venue,
                    "doi": result.doi or existing.doi,
                    "abstract": result.abstract or existing.abstract,
                    "pdf_url": result.pdf_url or existing.pdf_url,
                    "source_ids": self._merge_source_ids(existing.source_ids, result.source_ids),
                    "updated_at": now,
                }
            )
            self.papers[updated.id] = updated
            return updated

        paper = Paper(
            id=uuid4(),
            title=result.title,
            authors=result.authors,
            year=result.year,
            venue=result.venue,
            doi=result.doi,
            abstract=result.abstract,
            pdf_url=result.pdf_url,
            pdf_path=None,
            parse_status="metadata_only",
            source_ids=result.source_ids,
            created_at=now,
            updated_at=now,
        )
        self.papers[paper.id] = paper
        return paper

    async def delete_paper(self, paper_id: UUID) -> None:
        self.papers.pop(paper_id, None)
        self.memories.items = {
            key: item for key, item in self.memories.items.items() if item.paper_id != paper_id
        }
        for ids in self.members.values():
            if paper_id in ids:
                ids.remove(paper_id)
        self.assets.pop(paper_id, None)
        chunk_ids = {chunk.id for chunk in self.chunks.pop(paper_id, [])}
        self.pages.pop(paper_id, None)
        for chunk_id in chunk_ids:
            self.embeddings.pop(chunk_id, None)
        session_ids = {
            session_id
            for session_id, session in self.qa_sessions.items()
            if session.paper_id == paper_id
        }
        for session_id in session_ids:
            self.qa_sessions.pop(session_id, None)
        self.qa_messages = [item for item in self.qa_messages if item["paper_id"] != paper_id]
        self.agent_runs = {
            run_id: run for run_id, run in self.agent_runs.items() if run.paper_id != paper_id
        }
        self.checkpoints.rows = {k: v for k, v in self.checkpoints.rows.items() if k in self.agent_runs}
        self.agent_run_steps = [
            step for step in self.agent_run_steps if step.run_id in self.agent_runs
        ]

    async def create_uploaded_paper(
        self,
        title: str,
        authors: list[str],
        year: int | None,
        venue: str | None,
        abstract: str | None,
        doi: str | None,
        pdf_url: str | None,
        doc_format: DocumentFormat = "pdf",
    ) -> Paper:
        now = utcnow()
        paper = Paper(
            id=uuid4(),
            title=title,
            authors=authors,
            year=year,
            venue=venue,
            doi=doi,
            abstract=abstract,
            pdf_url=pdf_url,
            doc_format=doc_format,
            parse_status="metadata_only",
            source_ids=SourceIds(doi=doi),
            created_at=now,
            updated_at=now,
        )
        self.papers[paper.id] = paper
        return paper

    async def get_paper(self, paper_id: UUID) -> PaperDetail | None:
        paper = self.papers.get(paper_id)
        if not paper:
            return None
        chunks = self.chunks.get(paper_id, [])
        sections = sorted({chunk.section for chunk in chunks if chunk.section})
        return PaperDetail(
            **paper.model_dump(),
            pdf_asset=self.assets.get(paper_id),
            pages=self.pages.get(paper_id, []),
            chunks_count=len(chunks),
            sections=sections,
        )

    async def set_pdf_asset(
        self,
        paper_id: UUID,
        storage_path: str,
        original_filename: str | None,
        sha256: str | None,
        byte_size: int | None,
        mime_type: str | None = None,
    ) -> PdfAsset:
        now = utcnow()
        asset = PdfAsset(
            id=uuid4(),
            paper_id=paper_id,
            original_filename=original_filename,
            mime_type=mime_type,
            storage_path=storage_path,
            sha256=sha256,
            byte_size=byte_size,
            created_at=now,
        )
        self.assets[paper_id] = asset
        paper = self.papers[paper_id]
        self.papers[paper_id] = paper.model_copy(
            update={"pdf_path": storage_path, "parse_status": "queued", "updated_at": now}
        )
        return asset

    async def replace_pages_and_chunks(
        self,
        paper_id: UUID,
        pages: list[PdfPage],
        chunks: list[TextChunk],
        embeddings: dict[UUID, list[float]],
    ) -> None:
        old_chunk_ids = {chunk.id for chunk in self.chunks.get(paper_id, [])}
        self.pages[paper_id] = pages
        self.chunks[paper_id] = chunks
        for chunk_id in old_chunk_ids - set(embeddings):
            self.embeddings.pop(chunk_id, None)
        for chunk_id, embedding in embeddings.items():
            self.embeddings[chunk_id] = embedding
        await self.set_parse_status(paper_id, "ready")

    async def set_parse_status(self, paper_id: UUID, status: str) -> None:
        paper = self.papers[paper_id]
        self.papers[paper_id] = paper.model_copy(update={"parse_status": status, "updated_at": utcnow()})

    async def set_embedding_metadata(
        self,
        paper_id: UUID,
        provider: str,
        model: str,
        dimensions: int,
        version: str,
    ) -> None:
        paper = self.papers[paper_id]
        self.papers[paper_id] = paper.model_copy(
            update={
                "embedding_provider": provider,
                "embedding_model": model,
                "embedding_dimensions": dimensions,
                "embedding_version": version,
                "updated_at": utcnow(),
            }
        )

    async def search_chunks(
        self,
        paper_id: UUID,
        query: str,
        limit: int,
        *,
        lexical_query: str | None = None,
    ) -> list[TextChunk]:
        query_embedding = await self._embed_query(query)
        lexical = lexical_query or query
        scored: list[TextChunk] = []
        for chunk in self.chunks.get(paper_id, []):
            embedding = self.embeddings.get(chunk.id, [])
            vector_score = cosine_similarity(query_embedding, embedding)
            lexical_score = keyword_overlap(lexical, chunk.text)
            score = (0.72 * vector_score) + (0.28 * lexical_score)
            scored.append(chunk.model_copy(update={"score": round(score, 6)}))
        return sorted(scored, key=lambda item: item.score or 0, reverse=True)[:limit]

    async def _embed_query(self, query: str) -> list[float]:
        """Embed the query with the indexing provider so both sides match.

        The PostgreSQL backend embeds the query with
        ``create_embedding_provider(settings)``; the in-memory backend has to
        use the same provider, otherwise the cosine term compares vectors from
        two unrelated spaces and retrieval silently degrades to keyword-only.
        """
        if self.embedding_provider is not None:
            return await self.embedding_provider.embed_query(query)
        return stable_embedding(query, self.embedding_dimensions)

    async def get_chunk(self, paper_id: UUID, chunk_id: UUID) -> TextChunk | None:
        for chunk in self.chunks.get(paper_id, []):
            if chunk.id == chunk_id:
                return chunk
        return None

    async def create_project(self, name: str) -> ResearchProject:
        project = ResearchProject(id=uuid4(), name=name, created_at=utcnow())
        self.projects[project.id] = project
        self.members[project.id] = []
        return project

    async def list_projects(self) -> list[ResearchProject]:
        return list(reversed(self.projects.values()))

    async def list_documents(self, project_id: UUID | None = None) -> list[ProjectDocument]:
        ids = self.members.get(project_id, []) if project_id else reversed(self.papers)
        return [ProjectDocument.model_validate(self.papers[i], from_attributes=True) for i in ids]

    async def add_project_documents(self, project_id: UUID, ids: list[UUID]) -> None:
        if project_id not in self.projects or not set(ids).issubset(self.papers):
            raise KeyError("Unknown project or document")
        self.members[project_id] = list(dict.fromkeys(self.members[project_id] + ids))

    async def list_project_sessions(self, project_id: UUID) -> list[AgentSession]:
        return [s for s in reversed(self.qa_sessions.values()) if s.project_id == project_id]

    async def add_qa_message(
        self,
        paper_id: UUID | None,
        role: str,
        content: str,
        citations: list[dict],
        session_id: UUID | None = None,
        *, document_ids: list[UUID] | None = None, target_ids: list[UUID] | None = None,
        message_id: UUID | None = None,
    ) -> UUID:
        message_id = message_id or uuid4()
        if any(row["id"] == message_id for row in self.qa_messages):
            return message_id
        if document_ids and role == "assistant":
            self.qa_sessions[session_id] = self.qa_sessions[session_id].model_copy(update={"document_ids": document_ids})
        self.qa_messages.append(
            {
                "id": message_id,
                "paper_id": paper_id,
                "session_id": session_id,
                "document_ids": document_ids or [],
                "target_ids": target_ids or [],
                "role": role,
                "content": content,
                "citations": citations,
                "created_at": utcnow(),
            }
        )
        return message_id

    async def create_qa_session(self, paper_id: UUID | None, title: str | None = None, *, project_id: UUID | None = None, document_ids: list[UUID] | None = None) -> AgentSession:
        session = AgentSession(
            project_id=project_id, document_ids=document_ids or [],
            id=uuid4(),
            paper_id=paper_id,
            title=title,
            created_at=utcnow(),
        )
        self.qa_sessions[session.id] = session
        return session

    async def get_qa_session(self, session_id: UUID) -> AgentSession | None:
        return self.qa_sessions.get(session_id)

    async def list_qa_sessions(self, paper_id: UUID) -> list[AgentSession]:
        sessions = [session for session in self.qa_sessions.values() if session.paper_id == paper_id]
        return sorted(sessions, key=lambda session: session.created_at, reverse=True)

    async def list_qa_messages(self, session_id: UUID) -> list[AgentMessage]:
        messages = []
        for item in self.qa_messages:
            if item.get("session_id") != session_id:
                continue
            messages.append(
                AgentMessage(
                    id=item["id"],
                    session_id=item.get("session_id"),
                    document_ids=item.get("document_ids", []), target_ids=item.get("target_ids", []),
                    paper_id=item["paper_id"],
                    role=item["role"],
                    content=item["content"],
                    citations=item.get("citations") or [],
                    created_at=item["created_at"],
                )
            )
        return sorted(messages, key=lambda message: message.created_at)

    async def create_agent_run(
        self,
        session_id: UUID,
        paper_id: UUID | None,
        reasoning_level: str,
        strict_citations: bool,
        *, document_ids: list[UUID] | None = None, target_ids: list[UUID] | None = None,
    ) -> AgentRun:
        run = AgentRun(
            document_ids=document_ids or [], target_ids=target_ids or [],
            id=uuid4(),
            session_id=session_id,
            paper_id=paper_id,
            status="running",
            reasoning_level=reasoning_level,
            strict_citations=strict_citations,
            created_at=utcnow(),
        )
        self.agent_runs[run.id] = run
        return run

    async def complete_agent_run(
        self,
        run_id: UUID,
        status: str,
        error: str | None = None,
    ) -> None:
        run = self.agent_runs.get(run_id)
        if not run:
            return
        self.agent_runs[run_id] = run.model_copy(
            update={"status": status, "completed_at": utcnow(), "error": error}
        )

    async def add_agent_run_step(
        self,
        run_id: UUID,
        name: str,
        status: str,
        detail: str | None,
        elapsed_ms: int | None = None,
        payload: dict | None = None,
    ) -> AgentRunStep:
        step = AgentRunStep(
            id=uuid4(),
            run_id=run_id,
            name=name,
            status=status,
            detail=detail,
            elapsed_ms=elapsed_ms,
            payload=payload or {},
            created_at=utcnow(),
        )
        self.agent_run_steps.append(step)
        return step

    def _find_existing(self, result: PaperSearchResult) -> Paper | None:
        doi = normalize_doi(result.doi)
        if doi:
            for paper in self.papers.values():
                if normalize_doi(paper.doi) == doi:
                    return paper
        title_key = normalize_title(result.title)
        for paper in self.papers.values():
            if normalize_title(paper.title) == title_key:
                return paper
        return None

    @staticmethod
    def _merge_source_ids(left: SourceIds, right: SourceIds) -> SourceIds:
        values = left.model_dump()
        for key, value in right.model_dump().items():
            if value and not values.get(key):
                values[key] = value
        return SourceIds(**values)


def normalize_doi(doi: str | None) -> str | None:
    if not doi:
        return None
    value = doi.strip().lower()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:"):
        if value.startswith(prefix):
            value = value[len(prefix) :]
    return value or None


def normalize_title(title: str) -> str:
    normalized = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", title.lower())
    return " ".join(normalized.split())


def make_page(paper_id: UUID, page_number: int, width: float, height: float, text: str) -> PdfPage:
    return PdfPage(
        id=uuid4(),
        paper_id=paper_id,
        page_number=page_number,
        width=width,
        height=height,
        text=text,
        created_at=utcnow(),
    )


def make_chunk(
    paper_id: UUID,
    page_number: int,
    section: str | None,
    bbox: BoundingBox | None,
    text: str,
    locator: ChunkLocator | None = None,
) -> TextChunk:
    return TextChunk(
        id=uuid4(),
        paper_id=paper_id,
        page_number=page_number,
        section=section,
        bbox=bbox,
        locator=locator,
        text=text,
        token_count=max(1, len(text.split())),
        created_at=utcnow(),
    )
