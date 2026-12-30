import type { AgentChatEvent, AgentRunStep, AskPaperResponse, ChatMessage, PlanTask } from "./types";

export function finishTurn(item: ChatMessage, outcome: NonNullable<ChatMessage["outcome"]>, content: string): ChatMessage {
  if (item.outcome) return item;
  return {
    ...item, outcome, content, paused: false, reconnecting: false, planning: false, pending: false, streaming: false,
    steps: item.steps?.map((step) => {
      if (step.status === "waiting") return { ...step, status: "skipped" };
      if (step.status !== "running") return step;
      return { ...step, status: outcome === "error" ? "failed" : "cancelled" };
    }),
  };
}

// The assistant message owns its run. Late deltas can never replace a terminal response.
export function applyAgentEvent(item: ChatMessage, event: AgentChatEvent): ChatMessage {
  if (item.outcome || (item.runId && event.run_id && item.runId !== event.run_id)) return item;
  const data = event.payload;
  switch (event.event) {
    case "run_started":
      return { ...item, runId: event.run_id ?? undefined, document_ids: data.document_ids as string[], target_ids: data.target_ids as string[] };
    case "run_resumed":
    case "paused": {
      const paused = event.event === "paused";
      return {
        ...item, content: "", paused, pending: !paused, streaming: !paused, planning: false,
        recovered: Array.isArray(data.completed) ? data.completed.length : item.recovered,
        localOnly: paused ? item.localOnly : data.local_only === true,
        steps: item.steps?.map(step => step.status === "running" ? { ...step, status: "waiting" } : step),
      };
    }
    case "cancelled":
      return finishTurn(item, "cancelled", "");
    case "memory_retrieved":
      return { ...item, memoryRead: Number(data.count) };
    case "memory_saved":
      return data.status === "candidate"
        ? { ...item, memoryPending: (item.memoryPending || 0) + 1 }
        : { ...item, memorySaved: (item.memorySaved || 0) + 1 };
    case "memory_unavailable":
      return { ...item, memoryUnavailable: true };
    case "context_loaded":
      return { ...item, contextCount: Number(data.message_count) };
    case "query_rewritten":
      return { ...item, focus: String(data.focus || "") };
    case "planning_started":
      return { ...item, planning: true, planIntent: String(data.intent) };
    case "plan_created":
    case "plan_updated": {
      if (!Array.isArray(data.steps)) return item;
      const tasks: PlanTask[] = Array.isArray(data.tasks) ? data.tasks : [];
      const previous = new Map(item.steps?.map(step => [step.name, step]));
      return {
        ...item, planning: false,
        planIntent: String(data.intent || ""),
        planSource: String(data.source || ""),
        dimensions: Array.isArray(data.dimensions) ? data.dimensions : [],
        steps: data.steps.map(name => ({
          name, status: "waiting", ...previous.get(name),
          task: tasks.find(task => task.id === name),
        })),
      };
    }
    case "evidence_collected":
      return { ...item,
        missing: { ...item.missing, ...(data.missing as Record<string, string[]> | undefined) },
        evidenceCount: typeof data.count === "number"
        ? data.count : (item.evidenceCount || 0) + Number(data.additional || 0) };
    case "task_started":
    case "task_completed": {
      // Planned branches have matching tool events. Keep support for older streams.
      if (data.name) return item;
      const name = "D" + data.index + " · " + data.title;
      const steps = [...(item.steps || [])];
      const step: AgentRunStep = {
        name, status: event.event === "task_started" ? "running" : data.ok ? "succeeded" : "failed",
        count: typeof data.count === "number" ? data.count : undefined,
      };
      const index = steps.findIndex((old) => old.name === name);
      if (index >= 0) steps[index] = step;
      else steps.splice(Math.max(0, steps.length - 1), 0, step);
      return {...item, steps};
    }
    case "tool_started":
    case "tool_finished": {
      const step: AgentRunStep = {
        name: String(data.name || "tool"),
        detail: String(data.detail || ""),
        status: event.event === "tool_started" ? "running" : data.ok === false ? "failed" : "succeeded",
        questions: typeof data.questions === "number" ? data.questions : undefined,
        groups: typeof data.groups === "number" ? data.groups : undefined,
        mixedSplits: data.mixed_splits === true,
        citationCount: typeof data.citation_count === "number" ? data.citation_count : undefined,
        elapsedMs: typeof data.elapsed_ms === "number" ? data.elapsed_ms : undefined,
        count: typeof data.count === "number" ? data.count : undefined,
      };
      const steps = [...(item.steps || [])];
      const index = steps.findIndex((old) => old.name === step.name);
      if (index === -1) steps.push(step);
      else steps[index] = { ...steps[index], ...step };
      return { ...item, steps };
    }
    case "token":
      return typeof data.delta === "string" ? { ...item, content: item.content + data.delta } : item;
    case "final": {
      const response = data as unknown as AskPaperResponse;
      return {
        ...finishTurn(item, "final", readableAnswer(response.answer || "")),
        id: response.message_id,
        citations: response.citations || [],
        confidence: ["history-table", "clarification", "memory"].includes(response.model || "") ? undefined : response.confidence,
        provider: response.provider,
        model: response.model,
        corrected: Boolean(response.corrected),
      };
    }
    case "error":
      return finishTurn(item, "error", String(data.message || "Agent failed."));
    default:
      return item;
  }
}

function readableAnswer(raw: string) {
  const clean = raw.trim();
  if (!clean.startsWith("{")) return raw;
  try {
    const parsed = JSON.parse(clean) as { summary?: unknown };
    if (typeof parsed?.summary === "string" && parsed.summary.trim()) {
      return parsed.summary.trim();
    }
  } catch {
    // Not JSON after all: fall through and render the original text.
  }
  return raw;
}
