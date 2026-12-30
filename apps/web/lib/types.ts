export type ParseStatus = "metadata_only" | "queued" | "parsing" | "ready" | "failed";

export type DocumentFormat = "pdf" | "docx" | "markdown" | "txt";

export type LocatorKind = "pdf_bbox" | "docx_block" | "text_lines";

export type BlockType = "heading" | "paragraph" | "table" | "list";

export type ChunkLocator = {
  kind: LocatorKind;
  label: string;
  section?: string | null;
  page?: number | null;
  block_start?: number | null;
  block_end?: number | null;
  block_type?: BlockType | null;
  line_start?: number | null;
  line_end?: number | null;
};

export type SourceIds = {
  openalex?: string | null;
  semantic_scholar?: string | null;
  crossref?: string | null;
  arxiv?: string | null;
  doi?: string | null;
};

export type BoundingBox = {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
  page_width: number;
  page_height: number;
};

export type PaperSearchResult = {
  title: string;
  authors: string[];
  year?: number | null;
  venue?: string | null;
  doi?: string | null;
  abstract?: string | null;
  pdf_url?: string | null;
  citation_count?: number | null;
  source_ids: SourceIds;
  sources: string[];
  url?: string | null;
};

export type SourceStatus = {
  source: string;
  ok: boolean;
  count: number;
  error?: string | null;
  elapsed_ms?: number | null;
};

export type SearchPayload = {
  results: PaperSearchResult[];
  sources_status: SourceStatus[];
};

export type Paper = {
  id: string;
  title: string;
  authors: string[];
  year?: number | null;
  venue?: string | null;
  doi?: string | null;
  abstract?: string | null;
  pdf_url?: string | null;
  pdf_path?: string | null;
  doc_format?: DocumentFormat;
  parse_status: ParseStatus;
  source_ids: SourceIds;
  created_at: string;
  updated_at: string;
};

export type PdfAsset = {
  id: string;
  paper_id: string;
  original_filename?: string | null;
  mime_type?: string | null;
  storage_path: string;
  sha256?: string | null;
  byte_size?: number | null;
  created_at: string;
};

export type PdfPage = {
  id: string;
  paper_id: string;
  page_number: number;
  width: number;
  height: number;
  text: string;
  created_at: string;
};

export type TextChunk = {
  id: string;
  paper_id: string;
  page_number: number;
  section?: string | null;
  bbox?: BoundingBox | null;
  locator?: ChunkLocator | null;
  text: string;
  token_count: number;
  score?: number | null;
  created_at: string;
};

export type PaperDetail = Paper & {
  localFile?: File;
  pdf_asset?: PdfAsset | null;
  pages: PdfPage[];
  chunks_count: number;
  sections: string[];
};

export type ResearchProject = {id: string; name: string};
export type ProjectDocument = Pick<Paper, "id" | "title" | "doc_format" | "parse_status" | "updated_at">;

export type Citation = {
  document_id?: string | null;
  document_title?: string | null;
  document_version?: string | null;
  document_index?: number | null;
  evidence_id?: string | null;
  chunk_id: string;
  page_number: number;
  bbox?: BoundingBox | null;
  locator?: ChunkLocator | null;
  text: string;
  score?: number | null;
};

export type AskPaperResponse = {
  message_id?: string;
  answer: string;
  citations: Citation[];
  confidence: number;
  abstained: boolean;
  session_id?: string | null;
  provider?: string | null;
  model?: string | null;
  usage?: Record<string, unknown> | null;
  finish_reason?: string | null;
  /** The first answer failed citation verification and was corrected. */
  corrected?: boolean;
};

export type ReasoningLevel = "fast" | "balanced" | "deep";

export type MemoryScope = { project_id?: string; paper_id?: string };
export type MemoryCategory = "research_direction" | "technical_preference" | "research_history";
export type MemoryDraft = { category: MemoryCategory; content: string };
export type MemorySourceRef = { source_session_id: string; source_message_id: string };
export type MemoryItem = MemoryDraft & {
  id: string;
  status: "candidate" | "active" | "superseded";
  source_session_id?: string | null;
  source_message_id?: string | null;
  source_document_ids: string[];
  evidence_ids: string[];
  updated_at: string;
};

export type AgentScope = "current_paper" | {mode: "selected_documents"; document_ids: string[]};

export type AgentEventType =
  | "memory_retrieved"
  | "memory_saved"
  | "memory_unavailable"
  | "run_started"
  | "run_resumed"
  | "paused"
  | "cancelled"
  | "context_loaded"
  | "query_rewritten"
  | "planning_started"
  | "plan_created"
  | "plan_updated"
  | "evidence_collected"
  | "verification_started"
  | "task_started"
  | "task_completed"
  | "tool_started"
  | "tool_finished"
  | "token"
  | "final"
  | "error";

export type PlanTask = {
  id: string;
  tool: string;
  depends_on: string[];
  title?: string;
  index?: number;
  dimensions?: string[];
};

export type AgentRunStep = {
  task?: PlanTask;
  groups?: number;
  mixedSplits?: boolean;
  citationCount?: number;
  questions?: number;
  name: string;
  status: "waiting" | "running" | "succeeded" | "failed" | "skipped" | "cancelled";
  elapsedMs?: number;
  count?: number;
  detail?: string | null;
};

export type RunScope = { session_id: string } & ({ paper_id: string } | { project_id: string });
export type RunTarget = RunScope & { run_id: string };
export type RunSummary = {
  run_id: string;
  session_id: string;
  status: "running" | "paused" | "failed" | "cancelled" | "succeeded";
  user_message_id: string;
  answer_message_id?: string | null;
  completed: string[];
  pending: string[];
  revision: number;
};

export type AgentChatEvent = {
  sequence?: number | null;
  event: AgentEventType;
  run_id?: string | null;
  session_id?: string | null;
  payload: Record<string, unknown>;
};

export type AgentChatRequest = {
  memory_enabled?: boolean;
  session_id?: string | null;
  paper_id?: string;
  project_id?: string;
  message: string;
  scope: AgentScope;
  reasoning_level: ReasoningLevel;
  strict_citations: boolean;
  top_k?: number | null;
  llm_config?: LLMConfig | null;
  /** Stream provisional `token` events while the provider generates. */
  stream?: boolean;
};

export type ChatMessage = {
  id?: string;
  memoryRead?: number;
  memorySaved?: number;
  memoryPending?: number;
  memoryUnavailable?: boolean;
  role: "user" | "assistant";
  content: string;
  citations?: Citation[];
  confidence?: number;
  provider?: string | null;
  model?: string | null;
  steps?: AgentRunStep[];
  planning?: boolean;
  planSource?: string;
  planIntent?: string;
  dimensions?: string[];
  evidenceCount?: number;
  missing?: Record<string, string[]>;
  document_ids?: string[];
  target_ids?: string[];
  runId?: string;
  paused?: boolean;
  recovered?: number;
  localOnly?: boolean;
  reconnecting?: boolean;
  focus?: string;
  contextCount?: number;
  outcome?: "final" | "error" | "cancelled";
  pending?: boolean;
  /** Token events are still arriving; `final` will replace the text. */
  streaming?: boolean;
  corrected?: boolean;
};

export type AgentSession = {
  id: string;
  paper_id: string | null;
  project_id?: string | null;
  document_ids?: string[];
  title?: string | null;
  created_at: string;
};

export type LLMProviderId =
  | "openai"
  | "azure_openai"
  | "anthropic"
  | "gemini"
  | "deepseek"
  | "qwen"
  | "moonshot"
  | "zhipu"
  | "doubao"
  | "hunyuan"
  | "minimax"
  | "siliconflow"
  | "stepfun"
  | "xai"
  | "mistral"
  | "openrouter"
  | "ollama"
  | "custom_openai";

export type ModelOption = {
  id: string;
  label: string;
};

export type LLMProviderTemplate = {
  id: LLMProviderId;
  label: string;
  base_url?: string | null;
  api_key_required: boolean;
  api_key_label: string;
  models: ModelOption[];
  default_model: string;
  supports_custom_base_url: boolean;
};

export type LLMConfig = {
  provider: LLMProviderId;
  model: string;
  api_key?: string | null;
  base_url?: string | null;
  api_version?: string | null;
  options: {
    temperature: number;
    max_tokens: number;
  };
};

export type LLMTestResponse = {
  ok: boolean;
  provider: LLMProviderId;
  model: string;
  message: string;
};
