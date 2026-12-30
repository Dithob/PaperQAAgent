from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator

ParseStatus = Literal["metadata_only", "queued", "parsing", "ready", "failed"]
DocumentFormat = Literal["pdf", "docx", "markdown", "txt"]
LocatorKind = Literal["pdf_bbox", "docx_block", "text_lines"]
BlockType = Literal["heading", "paragraph", "table", "list"]
PaperSource = Literal["openalex", "semantic_scholar", "crossref", "arxiv", "upload", "pdf_url"]
ReasoningLevel = Literal["fast", "balanced", "deep"]
AgentScope = Literal["current_paper"]
AgentEventType = Literal[
    "run_started",
    "run_resumed",
    "paused",
    "cancelled",
    "context_loaded",
    "memory_retrieved",
    "memory_saved",
    "memory_unavailable",
    "query_rewritten",
    "planning_started",
    "plan_created",
    "plan_updated",
    "evidence_collected",
    "verification_started",
    "task_started",
    "task_completed",
    "tool_started",
    "tool_finished",
    "token",
    "final",
    "error",
]
AgentRunStatus = Literal["running", "paused", "succeeded", "failed", "cancelled"]


class SourceIds(BaseModel):
    openalex: str | None = None
    semantic_scholar: str | None = None
    crossref: str | None = None
    arxiv: str | None = None
    doi: str | None = None


class BoundingBox(BaseModel):
    x0: float
    y0: float
    x1: float
    y1: float
    page_width: float
    page_height: float


class ChunkLocator(BaseModel):
    kind: LocatorKind = "pdf_bbox"
    label: str
    section: str | None = None
    page: int | None = None
    block_start: int | None = None
    block_end: int | None = None
    block_type: BlockType | None = None
    line_start: int | None = None
    line_end: int | None = None


class PaperSearchResult(BaseModel):
    title: str
    authors: list[str] = Field(default_factory=list)
    year: int | None = None
    venue: str | None = None
    doi: str | None = None
    abstract: str | None = None
    pdf_url: str | None = None
    citation_count: int | None = None
    source_ids: SourceIds = Field(default_factory=SourceIds)
    sources: list[PaperSource] = Field(default_factory=list)
    url: str | None = None
    raw: dict[str, Any] = Field(default_factory=dict)


class SourceStatus(BaseModel):
    source: str
    ok: bool
    count: int = 0
    error: str | None = None
    elapsed_ms: int | None = None


class SearchResponse(BaseModel):
    query: str
    results: list[PaperSearchResult]
    sources_status: list[SourceStatus] = Field(default_factory=list)


class Paper(BaseModel):
    id: UUID
    title: str
    authors: list[str] = Field(default_factory=list)
    year: int | None = None
    venue: str | None = None
    doi: str | None = None
    abstract: str | None = None
    pdf_url: str | None = None
    pdf_path: str | None = None
    doc_format: DocumentFormat = "pdf"
    parse_status: ParseStatus = "metadata_only"
    source_ids: SourceIds = Field(default_factory=SourceIds)
    embedding_provider: str | None = None
    embedding_model: str | None = None
    embedding_dimensions: int | None = None
    embedding_version: str | None = None
    created_at: datetime
    updated_at: datetime


class PdfAsset(BaseModel):
    id: UUID
    paper_id: UUID
    original_filename: str | None = None
    mime_type: str | None = None
    storage_path: str
    sha256: str | None = None
    byte_size: int | None = None
    created_at: datetime


class PdfPage(BaseModel):
    id: UUID
    paper_id: UUID
    page_number: int
    width: float
    height: float
    text: str
    created_at: datetime


class TextChunk(BaseModel):
    id: UUID
    paper_id: UUID
    page_number: int
    section: str | None = None
    bbox: BoundingBox | None = None
    locator: ChunkLocator | None = None
    text: str
    token_count: int
    score: float | None = None
    created_at: datetime


class PaperDetail(Paper):
    pdf_asset: PdfAsset | None = None
    pages: list[PdfPage] = Field(default_factory=list)
    chunks_count: int = 0
    sections: list[str] = Field(default_factory=list)


class ImportPaperRequest(BaseModel):
    doi: str | None = None
    arxiv_id: str | None = None
    semantic_scholar_id: str | None = None
    openalex_id: str | None = None
    pdf_url: HttpUrl | None = None
    title: str | None = None
    authors: list[str] = Field(default_factory=list)
    year: int | None = None
    venue: str | None = None
    abstract: str | None = None
    parse_immediately: bool = True


class ImportPaperResponse(BaseModel):
    paper: PaperDetail
    imported_pdf: bool
    message: str


LLMProviderId = Literal[
    "openai",
    "azure_openai",
    "anthropic",
    "gemini",
    "deepseek",
    "qwen",
    "moonshot",
    "zhipu",
    "doubao",
    "hunyuan",
    "minimax",
    "siliconflow",
    "stepfun",
    "xai",
    "mistral",
    "openrouter",
    "ollama",
    "custom_openai",
]


class ModelOption(BaseModel):
    id: str
    label: str


class LLMProviderTemplate(BaseModel):
    id: LLMProviderId
    label: str
    base_url: str | None = None
    api_key_required: bool = True
    api_key_label: str = "API key"
    models: list[ModelOption] = Field(default_factory=list)
    default_model: str
    supports_custom_base_url: bool = False


class LLMOptions(BaseModel):
    temperature: float = Field(default=0.1, ge=0, le=2)
    max_tokens: int = Field(default=900, ge=128, le=8000)


class LLMConfig(BaseModel):
    provider: LLMProviderId = "openai"
    model: str
    api_key: str | None = None
    base_url: str | None = None
    api_version: str | None = None
    options: LLMOptions = Field(default_factory=LLMOptions)


class LLMTestResponse(BaseModel):
    ok: bool
    provider: LLMProviderId
    model: str
    message: str


class AskPaperRequest(BaseModel):
    memory_enabled: bool = True
    question: str = Field(min_length=2, max_length=4000)
    session_id: UUID | None = None
    top_k: int = Field(default=6, ge=1, le=12)
    llm_config: LLMConfig | None = None


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100, pattern=r"\S")


class ResearchProject(ProjectCreate):
    id: UUID
    created_at: datetime


class ProjectDocument(BaseModel):
    id: UUID
    title: str
    doc_format: DocumentFormat
    parse_status: ParseStatus
    updated_at: datetime
    embedding_provider: str | None = None


class ProjectDocuments(BaseModel):
    document_ids: list[UUID] = Field(min_length=1)


class DocumentScope(BaseModel):
    mode: Literal["selected_documents", "project_documents", "current_document"]
    document_ids: list[UUID] = Field(default_factory=list, max_length=12)
    active_document_id: UUID | None = None

    @model_validator(mode="after")
    def validate_selection(self):
        if len(set(self.document_ids)) != len(self.document_ids):
            raise ValueError("Duplicate documents in scope")
        if self.mode == "selected_documents" and not self.document_ids:
            raise ValueError("Select at least one document")
        if self.mode == "current_document" and not self.active_document_id:
            raise ValueError("Current document required")
        if self.mode != "selected_documents" and self.document_ids:
            raise ValueError("Only selected_documents accepts document_ids")
        return self


class Citation(BaseModel):
    document_id: UUID | None = None
    document_title: str | None = None
    document_version: str | None = None
    document_index: int | None = None
    evidence_id: str | None = None
    chunk_id: UUID
    page_number: int
    bbox: BoundingBox | None = None
    locator: ChunkLocator | None = None
    text: str
    score: float | None = None


class AskPaperResponse(BaseModel):
    answer: str
    citations: list[Citation]
    confidence: float = Field(ge=0, le=1)
    abstained: bool
    session_id: UUID | None = None
    provider: str | None = None
    model: str | None = None
    usage: dict[str, Any] | None = None
    finish_reason: str | None = None
    # True when the model's first answer failed citation verification and the
    # text returned to the client is a corrected or evidence-summary version.
    corrected: bool = False
    model_config = ConfigDict(json_schema_extra={"examples": []})


class AgentSession(BaseModel):
    id: UUID
    paper_id: UUID | None = None
    project_id: UUID | None = None
    document_ids: list[UUID] = Field(default_factory=list)
    title: str | None = None
    created_at: datetime


class AgentMessage(BaseModel):
    id: UUID
    session_id: UUID | None = None
    paper_id: UUID | None
    document_ids: list[UUID] = Field(default_factory=list)
    target_ids: list[UUID] = Field(default_factory=list)
    role: Literal["user", "assistant"]
    content: str
    citations: list[Citation] = Field(default_factory=list)
    created_at: datetime


class AgentRun(BaseModel):
    id: UUID
    session_id: UUID
    paper_id: UUID | None
    document_ids: list[UUID] = Field(default_factory=list)
    target_ids: list[UUID] = Field(default_factory=list)
    status: AgentRunStatus = "running"
    reasoning_level: ReasoningLevel = "balanced"
    strict_citations: bool = True
    created_at: datetime
    completed_at: datetime | None = None
    error: str | None = None


class AgentRunStep(BaseModel):
    id: UUID
    run_id: UUID
    name: str
    status: AgentRunStatus = "running"
    detail: str | None = None
    elapsed_ms: int | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class EvidenceItem(BaseModel):
    chunk_id: UUID
    page_number: int
    section: str | None = None
    bbox: BoundingBox | None = None
    locator: ChunkLocator | None = None
    text: str
    score: float | None = None


class EvidencePacket(BaseModel):
    paper_id: UUID
    question: str
    items: list[EvidenceItem] = Field(default_factory=list)


class AnswerClaim(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    evidence_chunk_ids: list[UUID] = Field(min_length=1, max_length=8)


class GroundedAnswer(BaseModel):
    summary: str = Field(default="", max_length=4000)
    claims: list[AnswerClaim] = Field(default_factory=list, max_length=20)
    abstained: bool = False


MemoryCategory = Literal["research_direction", "technical_preference", "research_history"]
MemoryStatus = Literal["candidate", "active", "superseded"]


class MemoryScope(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    project_id: UUID | None = None
    paper_id: UUID | None = None

    @model_validator(mode="after")
    def single_scope(self):
        if self.project_id and self.paper_id:
            raise ValueError("Specify only one memory scope")
        return self


class MemoryCreate(MemoryScope):
    category: MemoryCategory
    content: str
    source_session_id: UUID | None = None
    source_message_id: UUID | None = None


class MemoryUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: str | None = None
    category: MemoryCategory | None = None
    status: Literal["active"] | None = None


class MemoryItem(MemoryCreate):
    id: UUID
    status: MemoryStatus
    source_document_ids: list[UUID] = Field(default_factory=list)
    evidence_ids: list[UUID] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime

    @property
    def scope(self) -> MemoryScope:
        return MemoryScope(project_id=self.project_id, paper_id=self.paper_id)


class AgentChatRequest(BaseModel):
    memory_enabled: bool = True
    session_id: UUID | None = None
    paper_id: UUID | None = None
    project_id: UUID | None = None
    message: str = Field(min_length=2, max_length=4000)
    scope: AgentScope | DocumentScope = "current_paper"
    reasoning_level: ReasoningLevel = "balanced"
    strict_citations: bool = True
    top_k: int | None = Field(default=None, ge=1, le=12)
    llm_config: LLMConfig | None = None
    # Ask the agent to emit `token` events while the provider generates. The
    # streamed text is provisional: `final` stays authoritative because the
    # answer is still verified before it is returned.
    stream: bool = False


    @model_validator(mode="after")
    def validate_owner(self):
        if bool(self.project_id) == bool(self.paper_id):
            raise ValueError("Specify exactly one project_id or paper_id")
        if self.paper_id and isinstance(self.scope, DocumentScope):
            raise ValueError("Document scope requires a project")
        if self.project_id and self.scope == "current_paper" and not self.session_id:
            raise ValueError("A new project session requires a document scope")
        return self


class RunSummary(BaseModel):
    run_id: UUID
    session_id: UUID
    status: AgentRunStatus
    user_message_id: UUID
    answer_message_id: UUID | None = None
    completed: list[str] = Field(default_factory=list)
    pending: list[str] = Field(default_factory=list)
    revision: int = 0


class AgentChatEvent(BaseModel):
    sequence: int | None = None
    event: AgentEventType
    run_id: UUID | None = None
    session_id: UUID | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
