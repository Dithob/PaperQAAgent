import type {
  AgentChatEvent,
  AgentChatRequest,
  AgentSession,
  RunScope,
  RunTarget,
  RunSummary,
  ChatMessage,
  LLMConfig,
  MemoryItem,
  MemoryDraft,
  MemoryScope,
  MemorySourceRef,
  LLMProviderTemplate,
  LLMTestResponse,
  PaperDetail,
  PaperSearchResult,
  ProjectDocument,
  ResearchProject,
  SearchPayload
} from "./types";

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

async function parseJson<T>(response: Response): Promise<T> {
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = payload?.detail || response.statusText;
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return payload as T;
}

export async function searchPapers(params: {
  q: string;
  source: string;
  yearFrom?: string;
  yearTo?: string;
  hasPdf?: boolean;
  limit?: number;
}): Promise<SearchPayload> {
  const searchParams = new URLSearchParams({
    q: params.q,
    source: params.source,
    limit: String(params.limit || 12)
  });
  if (params.yearFrom) searchParams.set("year_from", params.yearFrom);
  if (params.yearTo) searchParams.set("year_to", params.yearTo);
  if (params.hasPdf !== undefined) searchParams.set("has_pdf", String(params.hasPdf));
  const response = await fetch(`${API_URL}/api/papers/search?${searchParams.toString()}`);
  const payload = await parseJson<SearchPayload>(response);
  return {
    results: payload.results || [],
    sources_status: payload.sources_status || []
  };
}

export async function importPaper(result: PaperSearchResult): Promise<PaperDetail> {
  const response = await fetch(`${API_URL}/api/papers/import`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      doi: result.doi,
      arxiv_id: result.source_ids?.arxiv,
      semantic_scholar_id: result.source_ids?.semantic_scholar,
      openalex_id: result.source_ids?.openalex,
      pdf_url: result.pdf_url,
      title: result.title,
      authors: result.authors,
      year: result.year,
      venue: result.venue,
      abstract: result.abstract,
      parse_immediately: true
    })
  });
  const payload = await parseJson<{ paper: PaperDetail }>(response);
  const paper = hydratePaperDetail(payload.paper);
  return getPaper(paper.id).catch(() => paper);
}

export async function uploadPaper(form: FormData): Promise<PaperDetail> {
  const response = await fetch(`${API_URL}/api/papers/upload`, {
    method: "POST",
    body: form
  });
  const payload = await parseJson<{ paper: PaperDetail }>(response);
  const file = form.get("file");
  return { ...hydratePaperDetail(payload.paper), localFile: file instanceof File ? file : undefined };
}

export async function getPaper(id: string): Promise<PaperDetail> {
  const response = await fetch(`${API_URL}/api/papers/${id}`);
  return hydratePaperDetail(await parseJson<PaperDetail>(response));
}

export async function streamAgentChat(
  payload: AgentChatRequest,
  onEvent: (event: AgentChatEvent) => void,
  signal?: AbortSignal
): Promise<void> {
  const response = await fetch(`${API_URL}/api/agent/chat/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      ...payload,
      llm_config: payload.llm_config || undefined
    }),
    signal
  });
  return readAgentEvents(response, onEvent);
}

const runsUrl = API_URL + "/api/agent/runs/";

export async function latestRun(scope: RunScope) {
  return parseJson<RunSummary | null>(await fetch(runsUrl + "latest?" + new URLSearchParams(scope), { cache: "no-store" }));
}

export async function subscribeRun(
  { run_id, ...scope }: RunTarget, onEvent: (event: AgentChatEvent) => void, signal: AbortSignal, after = 0
) {
  const query = new URLSearchParams({ ...scope, after: String(after) });
  const response = await fetch(runsUrl + run_id + "/events?" + query, { signal, cache: "no-store" });
  return readAgentEvents(response, onEvent);
}

export async function controlRun(
  { run_id, ...scope }: RunTarget, action: "pause" | "resume" | "cancel", config?: LLMConfig | null
) {
  return parseJson<RunSummary>(await fetch(runsUrl + run_id + "/" + action + "?" + new URLSearchParams(scope), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: action === "resume" && config ? JSON.stringify(config) : undefined,
  }));
}

async function readAgentEvents(response: Response, onEvent: (event: AgentChatEvent) => void) {
  if (!response.ok || !response.body) {
    const detail = await response.text().catch(() => response.statusText);
    throw new Error(detail || response.statusText);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      const parts = buffer.split(/\r?\n\r?\n/);
      buffer = done ? "" : parts.pop() || "";
      for (const part of parts) {
        const event = parseSseEvent(part);
        if (!event) continue;
        onEvent(event);
        if (["final", "error", "paused", "cancelled"].includes(event.event)) return;
      }
      if (done) throw new Error("Agent stream closed before a final answer.");
    }
  } finally {
    await reader.cancel().catch(() => undefined);
    reader.releaseLock();
  }
}

export async function listProjects() {
  return parseJson<ResearchProject[]>(await fetch(API_URL + "/api/projects"));
}

export async function createProject(name: string) {
  return parseJson<ResearchProject>(await fetch(API_URL + "/api/projects", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({name}),
  }));
}

export async function listDocuments(projectId?: string) {
  const path = projectId ? "/api/projects/" + projectId + "/documents" : "/api/papers";
  return parseJson<ProjectDocument[]>(await fetch(API_URL + path));
}

export async function addDocuments(projectId: string, ids: string[]) {
  return parseJson<ProjectDocument[]>(await fetch(API_URL + "/api/projects/" + projectId + "/documents", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({document_ids: ids}),
  }));
}

export async function projectSource(projectId: string, documentId: string, chunkId?: string) {
  const response = await fetch(API_URL + "/api/projects/" + projectId + "/documents/" + documentId +
    (chunkId ? "?chunk_id=" + encodeURIComponent(chunkId) : ""));
  return hydratePaperDetail(await parseJson<PaperDetail>(response));
}

export async function listAgentSessions(paperId: string, project = false): Promise<AgentSession[]> {
  const response = await fetch(project ? API_URL + "/api/projects/" + paperId + "/sessions" : `${API_URL}/api/agent/sessions?paper_id=${encodeURIComponent(paperId)}`);
  return parseJson<AgentSession[]>(response);
}

export async function listAgentMessages(sessionId: string, paperId: string, project = false): Promise<ChatMessage[]> {
  const response = await fetch(
    project ? API_URL + "/api/projects/" + paperId + "/sessions/" + sessionId + "/messages" : `${API_URL}/api/agent/sessions/${sessionId}/messages?paper_id=${encodeURIComponent(paperId)}`
  );
  const payload = await parseJson<Array<ChatMessage & { citations?: unknown }>>(response);
  return payload.map((message) => ({
    document_ids: message.document_ids,
    target_ids: message.target_ids,
    id: message.id,
    role: message.role,
    content: message.content,
    citations: Array.isArray(message.citations) ? message.citations as never : []
  }));
}

export async function getLlmProviderTemplates(): Promise<LLMProviderTemplate[]> {
  const response = await fetch(`${API_URL}/api/settings/llm/providers`);
  return parseJson<LLMProviderTemplate[]>(response);
}

export async function testLlmConfig(config: LLMConfig): Promise<LLMTestResponse> {
  const response = await fetch(`${API_URL}/api/llm/test`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(config)
  });
  return parseJson<LLMTestResponse>(response);
}

export function pdfFileUrl(paper: PaperDetail | null): string | null {
  if (!paper?.pdf_asset) return null;
  const filename = paper.pdf_asset.storage_path.split(/[\\/]/).pop();
  return filename ? `${API_URL}/files/pdfs/${encodeURIComponent(filename)}` : null;
}

export function hydratePaperDetail(paper: PaperDetail): PaperDetail {
  return {
    ...paper,
    authors: paper.authors || [],
    pages: paper.pages || [],
    chunks_count: paper.chunks_count || 0,
    sections: paper.sections || []
  };
}

function parseSseEvent(raw: string): AgentChatEvent | null {
  const dataLine = raw.split("\n").find((line) => line.startsWith("data:"));
  if (!dataLine) return null;
  try {
    return JSON.parse(dataLine.slice(5)) as AgentChatEvent;
  } catch {
    return null;
  }
}

function memoryUrl(scope: MemoryScope, id?: string) {
  const url = new URL(API_URL + "/api/memories" + (id ? "/" + id : ""), window.location.origin);
  if (scope.project_id) url.searchParams.set("project_id", scope.project_id);
  if (scope.paper_id) url.searchParams.set("paper_id", scope.paper_id);
  return url;
}

export async function listMemories(scope: MemoryScope) {
  return parseJson<MemoryItem[]>(await fetch(memoryUrl(scope), { cache: "no-store" }));
}

export async function createMemory(scope: MemoryScope, data: MemoryDraft, source?: MemorySourceRef) {
  return parseJson<MemoryItem>(await fetch(memoryUrl({}), {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...scope, ...data, ...source }),
  }));
}

export async function updateMemory(scope: MemoryScope, id: string, data: MemoryDraft | { status: "active" }) {
  return parseJson<MemoryItem>(await fetch(memoryUrl(scope, id), {
    method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
  }));
}

export async function deleteMemory(scope: MemoryScope, id: string) {
  const response = await fetch(memoryUrl(scope, id), { method: "DELETE" });
  if (!response.ok) await parseJson(response);
}
