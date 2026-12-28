"use client";

import {
  Bot,
  Check,
  CheckCircle2,
  Copy,
  FileUp,
  Loader2,
  MessageSquare,
  MessageSquarePlus,
  Send,
  Settings,
  Sparkles,
  Square,
  Target,
  XCircle,
} from "lucide-react";
import { FormEvent, KeyboardEvent, ReactNode, useEffect, useEffectEvent, useRef, useState } from "react";
import { listAgentMessages, listAgentSessions, streamAgentChat, uploadPaper } from "../lib/api";
import { formatParseStatus, useI18n } from "../lib/i18n";
import type {
  AgentChatEvent,
  AgentRunStep,
  AgentSession,
  AskPaperResponse,
  ChatMessage,
  Citation,
  LLMConfig,
  PaperDetail,
  ReasoningLevel,
} from "../lib/types";

type Props = {
  paper: PaperDetail | null;
  llmConfig: LLMConfig | null;
  activeCitationId?: string | null;
  onCitationSelected: (citation: Citation | null, reveal?: boolean) => void;
  onPaperSelected: (paper: PaperDetail) => void;
  onOpenSettings: () => void;
  onNotice: (message: string, tone?: "error") => void;
};

export function AgentChat({
  paper,
  llmConfig,
  activeCitationId,
  onCitationSelected,
  onPaperSelected,
  onOpenSettings,
  onNotice,
}: Props) {
  const { t } = useI18n();
  const [message, setMessage] = useState("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [sessions, setSessions] = useState<AgentSession[]>([]);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [pendingSession, setPendingSession] = useState<string | null>(paper ? "" : null);
  const loadingHistory = pendingSession !== null;
  const requests = useRef({ history: 0, list: 0 });
  const [reasoningLevel, setReasoningLevel] = useState<ReasoningLevel>("balanced");
  const [strictCitations, setStrictCitations] = useState(true);
  const [loading, setLoading] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [copiedIndex, setCopiedIndex] = useState<number | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);
  const messagesContainerRef = useRef<HTMLDivElement | null>(null);
  const activeRequestRef = useRef<AbortController | null>(null);
  const paperId = paper?.id || null;

  const restoreSession = useEffectEvent((first?: AgentSession) => {
    if (first) void switchSession(first.id);
    else setPendingSession(null);
  });
  const reportHistoryFailure = useEffectEvent(() => onNotice(t.historyFailed));

  useEffect(() => {
    if (!paperId) return;
    const counters = requests.current;
    const request = ++counters.history;
    listAgentSessions(paperId)
      .then((loadedSessions) => {
        if (request !== counters.history) return;
        setSessions(loadedSessions);
        restoreSession(loadedSessions[0]);
      })
      .catch(() => {
        if (request !== counters.history) return;
        setPendingSession(null);
        reportHistoryFailure();
      });
    return () => {
      counters.history++;
      counters.list++;
      activeRequestRef.current?.abort();
      activeRequestRef.current = null;
    };
  }, [paperId]);

  useEffect(() => {
    const container = messagesContainerRef.current;
    if (!container) return;
    container.scrollTop = container.scrollHeight;
  }, [messages, loadingHistory]);

  async function switchSession(nextSessionId: string) {
    if (!paperId || loading) return;
    if (!nextSessionId) return startNewSession();
    const request = ++requests.current.history;
    setPendingSession(nextSessionId);
    try {
      const history = await listAgentMessages(nextSessionId, paperId);
      if (request !== requests.current.history) return;
      // Commit the send target and its history together, only after a successful load.
      setSessionId(nextSessionId);
      setMessages(history);
      setCopiedIndex(null);
      onCitationSelected(null);
    } catch {
      if (request === requests.current.history) onNotice(t.historyFailed);
    } finally {
      if (request === requests.current.history) setPendingSession(null);
    }
  }

  function startNewSession() {
    if (loading) return;
    requests.current.history++;
    setPendingSession(null);
    setSessionId(null);
    setMessages([]);
    setCopiedIndex(null);
    onCitationSelected(null);
    onNotice(t.newSessionNotice);
  }

  async function sendQuestion(rawQuestion: string) {
    const clean = rawQuestion.trim();
    if (!paper) {
      onNotice(t.needPaperNotice);
      return;
    }
    if (paper.parse_status !== "ready") {
      onNotice(t.paperNotReadyNotice(paper.parse_status));
      return;
    }
    if (!clean || loading || loadingHistory) return;

    setMessage("");
    setLoading(true);
    const controller = new AbortController();
    activeRequestRef.current = controller;
    const pendingIndex = messages.length + 1;
    setMessages((current) => [
      ...current,
      { role: "user", content: clean },
      { role: "assistant", content: "", steps: [], pending: true, streaming: true },
    ]);

    try {
      await streamAgentChat(
        {
          session_id: sessionId,
          paper_id: paper.id,
          message: clean,
          scope: "current_paper",
          reasoning_level: reasoningLevel,
          strict_citations: strictCitations,
          llm_config: llmConfig || undefined,
          stream: true,
        },
        (event) => {
          if (!controller.signal.aborted) handleAgentEvent(event, pendingIndex);
        },
        controller.signal
      );
      // Refresh sessions list quietly if a new session was created.
      if (!controller.signal.aborted) {
        const request = ++requests.current.list;
        listAgentSessions(paper.id)
          .then((updated) => {
            if (request === requests.current.list) setSessions(updated);
          })
          .catch(() => undefined);
      }
    } catch (error) {
      if (controller.signal.aborted) {
        updatePending(pendingIndex, {
          content: t.cancelledMessage,
          pending: false,
          streaming: false,
        });
        return;
      }
      const detail = error instanceof Error ? error.message : "Agent request failed.";
      onNotice(detail, "error");
      updatePending(pendingIndex, { content: detail, pending: false, streaming: false });
    } finally {
      if (activeRequestRef.current === controller) activeRequestRef.current = null;
      setLoading(false);
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    await sendQuestion(message);
  }

  function handleComposerKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (
      event.key === "Enter" &&
      !event.shiftKey &&
      !event.nativeEvent.isComposing
    ) {
      event.preventDefault();
      if (paper && !loading && message.trim()) {
        void sendQuestion(message);
      }
    }
  }

  function stopGeneration() {
    activeRequestRef.current?.abort();
  }

  function handleAgentEvent(event: AgentChatEvent, pendingIndex: number) {
    if (event.session_id) setSessionId(event.session_id);
    if (event.event === "tool_started" || event.event === "tool_finished") {
      const name = String(event.payload.name || "tool");
      const detail = String(event.payload.detail || "");
      const okFlag = event.payload.ok;
      const status =
        event.event === "tool_finished"
          ? okFlag === false
            ? "failed"
            : "succeeded"
          : "running";
      appendOrUpdateStep(pendingIndex, { name, detail, status });
    }
    if (event.event === "token") {
      const delta = typeof event.payload.delta === "string" ? event.payload.delta : "";
      if (!delta) return;
      setMessages((current) =>
        current.map((item, itemIndex) =>
          itemIndex === pendingIndex
            ? { ...item, content: item.content + delta, streaming: true }
            : item
        )
      );
    }
    if (event.event === "final") {
      const response = event.payload as unknown as AskPaperResponse;
      updatePending(pendingIndex, {
        content: readableAnswer(response.answer || ""),
        citations: response.citations || [],
        confidence: response.confidence,
        provider: response.provider,
        model: response.model,
        pending: false,
        streaming: false,
        corrected: Boolean(response.corrected),
      });
      onCitationSelected(response.citations?.[0] ?? null, false);
    }
    if (event.event === "error") {
      updatePending(pendingIndex, {
        content: String(event.payload.message || "Agent failed."),
        pending: false,
        streaming: false,
      });
    }
  }

  function appendOrUpdateStep(index: number, step: AgentRunStep) {
    setMessages((current) =>
      current.map((item, itemIndex) => {
        if (itemIndex !== index) return item;
        const steps = item.steps || [];
        const existing = steps.findIndex((candidate) => candidate.name === step.name);
        const nextSteps =
          existing >= 0
            ? steps.map((candidate, stepIndex) =>
                stepIndex === existing ? { ...candidate, ...step } : candidate
              )
            : [...steps, step];
        return { ...item, steps: nextSteps };
      })
    );
  }

  function updatePending(index: number, patch: Partial<ChatMessage>) {
    setMessages((current) =>
      current.map((item, itemIndex) => (itemIndex === index ? { ...item, ...patch } : item))
    );
  }

  async function handleComposerUpload(files: FileList | null) {
    const file = files?.[0];
    if (!file) return;
    setUploading(true);
    try {
      const form = new FormData();
      form.set("file", file);
      form.set("parse_immediately", "true");
      const nextPaper = await uploadPaper(form);
      onPaperSelected(nextPaper);
      onNotice(t.uploadedReadyNotice);
    } catch (error) {
      onNotice(error instanceof Error ? error.message : "Upload failed.", "error");
    } finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  async function copyMessageContent(content: string, index: number) {
    try {
      await navigator.clipboard.writeText(content);
      setCopiedIndex(index);
      window.setTimeout(() => {
        setCopiedIndex((current) => (current === index ? null : current));
      }, 1800);
    } catch {
      // Ignore clipboard failures in restricted environments.
    }
  }

  const selectedId = pendingSession ?? sessionId ?? "";
  const modelLabel = llmConfig
    ? `${llmConfig.provider}/${llmConfig.model}`
    : t.modelFallbackLabel;

  return (
    <main className="pane agent-pane">
      <div className="agent-thread">
        <div className="agent-header">
          <div className="agent-header-main">
            <p className="section-title">{t.agentEyebrow}</p>
            <h1 title={paper?.title || undefined}>
              {paper?.title || t.agentEmptyPaperTitle}
            </h1>
          </div>
          <div className="agent-header-actions">
            {paper && sessions.length > 0 ? (
              <select
                className="select session-select"
                value={selectedId}
                onChange={(event) => void switchSession(event.target.value)}
                title={t.sessionHistoryLabel}
                disabled={loading}
              >
                <option value="">{t.newSessionButton}</option>
                {selectedId && !sessions.some((item) => item.id === selectedId) ? (
                  <option value={selectedId}>{messages[0]?.content || t.newSessionButton}</option>
                ) : null}
                {sessions.map((session, idx) => (
                  <option key={session.id} value={session.id}>
                    {session.title || `${t.sessionHistoryLabel} #${sessions.length - idx}`}
                  </option>
                ))}
              </select>
            ) : null}

            {paper && (messages.length > 0 || pendingSession) ? (
              <button
                type="button"
                className="secondary-button"
                onClick={startNewSession}
                disabled={loading}
                style={{ minHeight: 32, padding: "0 10px", fontSize: 12 }}
              >
                <MessageSquarePlus size={14} />
                {t.newSessionButton}
              </button>
            ) : null}

            <span className={`status-badge ${paper?.parse_status || ""}`}>
              <CheckCircle2 size={13} />
              {formatParseStatus(paper?.parse_status, t)}
            </span>
          </div>
        </div>

        <div className="agent-messages" ref={messagesContainerRef} aria-busy={loadingHistory}>
          {loadingHistory ? (
            <div className="small-muted" role="status">{t.loadingHistory}</div>
          ) : messages.length === 0 ? (
            !paper ? (
              <div className="agent-onboarding">
                <div className="onboarding-hero">
                  <div className="onboarding-title-row">
                    <div className="onboarding-badge-icon">
                      <Bot size={22} />
                    </div>
                    <div>
                      <h2>{t.emptyNoPaperHeading}</h2>
                      <p>{t.emptyNoPaperDesc}</p>
                    </div>
                  </div>
                  <div className="workflow-steps-grid">
                    <div className="workflow-step-card">
                      <div className="workflow-step-title">{t.emptyNoPaperStep1Title}</div>
                      <div className="workflow-step-desc">{t.emptyNoPaperStep1Desc}</div>
                    </div>
                    <div className="workflow-step-card">
                      <div className="workflow-step-title">{t.emptyNoPaperStep2Title}</div>
                      <div className="workflow-step-desc">{t.emptyNoPaperStep2Desc}</div>
                    </div>
                    <div className="workflow-step-card">
                      <div className="workflow-step-title">{t.emptyNoPaperStep3Title}</div>
                      <div className="workflow-step-desc">{t.emptyNoPaperStep3Desc}</div>
                    </div>
                  </div>
                  <div>
                    <button
                      type="button"
                      className="primary-button"
                      onClick={() => fileRef.current?.click()}
                      disabled={uploading}
                    >
                      {uploading ? <Loader2 size={15} className="spin" /> : <FileUp size={15} />}
                      {t.emptyUploadAction}
                    </button>
                  </div>
                </div>
              </div>
            ) : (
              <div className="agent-onboarding">
                <div className="onboarding-hero">
                  <div className="onboarding-title-row">
                    <div className="onboarding-badge-icon">
                      <Sparkles size={21} />
                    </div>
                    <div>
                      <h2>{t.emptyReadyHeading}</h2>
                      <p>{t.emptyReadyDesc}</p>
                    </div>
                  </div>
                  <div className="starter-grid">
                    {t.starterPrompts.map((item) => (
                      <button
                        type="button"
                        key={item.prompt}
                        className="starter-chip"
                        disabled={paper.parse_status !== "ready" || loading}
                        onClick={() => void sendQuestion(item.prompt)}
                      >
                        <span className="starter-chip-label">
                          <Sparkles size={12} />
                          {item.label}
                        </span>
                        <span className="starter-chip-prompt">{item.prompt}</span>
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            )
          ) : null}

          {!loadingHistory && messages.map((item, index) => (
            <article className={`message agent-message ${item.role}`} key={`${item.role}-${index}`}>
              <div className="message-header">
                <div className="message-author">
                  <span className="author-avatar">
                    {item.role === "user" ? <MessageSquare size={12} /> : <Bot size={13} />}
                  </span>
                  <span>{item.role === "user" ? t.roleUser : t.roleAgent}</span>
                </div>

                <div className="message-badges">
                  {item.role === "assistant" && typeof item.confidence === "number" ? (
                    <span className="meta-tag coverage">
                      {t.coverageLabel((item.confidence * 100).toFixed(0))}
                    </span>
                  ) : null}
                  {item.role === "assistant" && item.model ? (
                    <span className="meta-tag">
                      {item.provider || "llm"}/{item.model}
                    </span>
                  ) : null}
                  {item.corrected ? (
                    <span className="status-badge corrected" title={t.correctedTooltip}>
                      {t.correctedBadge}
                    </span>
                  ) : null}
                  {item.role === "assistant" && item.content && !item.pending ? (
                    <button
                      type="button"
                      className="ghost-button"
                      onClick={() => void copyMessageContent(item.content, index)}
                      title={t.copyAnswer}
                    >
                      {copiedIndex === index ? <Check size={13} /> : <Copy size={13} />}
                      {copiedIndex === index ? t.copiedAnswer : t.copyAnswer}
                    </button>
                  ) : null}
                </div>
              </div>

              {item.steps?.length ? (
                <div className="run-steps">
                  {item.steps.map((step) => (
                    <span
                      className={`run-step ${step.status}`}
                      key={step.name}
                      title={step.detail || step.name}
                    >
                      {step.status === "running" ? (
                        <Loader2 size={12} className="spin" />
                      ) : step.status === "failed" ? (
                        <XCircle size={12} />
                      ) : (
                        <CheckCircle2 size={12} />
                      )}
                      {t.stepLabels[step.name] || step.name}
                    </span>
                  ))}
                </div>
              ) : null}

              {item.content ? (
                <div className="answer-text">
                  {item.role === "user" ? item.content : (
                    <FormattedAnswer
                      text={item.content}
                      citations={item.citations ?? []}
                      onCitationSelected={onCitationSelected}
                    />
                  )}
                  {item.streaming && item.pending ? <span className="stream-caret" /> : null}
                </div>
              ) : null}

              {item.pending && !item.content ? (
                <div className="small-muted" style={{ display: "flex", alignItems: "center", gap: 7 }}>
                  <Loader2 size={14} className="spin" />
                  {t.readingEvidence}
                </div>
              ) : null}

              {item.citations?.length ? (
                <div className="evidence-section">
                  <div className="evidence-section-title">
                    <Target size={13} />
                    {t.evidenceSectionLabel(item.citations.length)}
                  </div>
                  <div className="evidence-list">
                    {item.citations.map((citation) => {
                      const isActive = activeCitationId === citation.chunk_id;
                      const scorePct =
                        typeof citation.score === "number"
                          ? Math.min(100, Math.max(10, Math.round(citation.score * 100)))
                          : 0;
                      return (
                        <button
                          type="button"
                          className={`evidence-card ${isActive ? "active" : ""}`}
                          key={citation.chunk_id}
                          onClick={() => onCitationSelected(citation)}
                        >
                          <div className="evidence-card-top">
                            <span className="evidence-page-badge">
                              <Target size={12} />
                              Page {citation.page_number}
                            </span>
                            {typeof citation.score === "number" ? (
                              <span className="evidence-score-wrap">
                                <span>
                                  {t.scoreLabel} {citation.score.toFixed(3)}
                                </span>
                                <span className="score-meter" aria-hidden="true">
                                  <span
                                    className="score-meter-fill"
                                    style={{ width: `${scorePct}%` }}
                                  />
                                </span>
                              </span>
                            ) : null}
                          </div>
                          <div className="evidence-excerpt">{trim(citation.text, 260)}</div>
                        </button>
                      );
                    })}
                  </div>
                </div>
              ) : null}
            </article>
          ))}
        </div>

        <form className="agent-composer" onSubmit={submit}>
          <textarea
            className="textarea composer-input"
            value={message}
            onChange={(event) => setMessage(event.target.value)}
            onKeyDown={handleComposerKeyDown}
            placeholder={paper ? t.composerPlaceholderReady : t.composerPlaceholderNoPaper}
            disabled={loading || loadingHistory}
          />
          <div className="composer-toolbar">
            <button
              type="button"
              className="secondary-button model-button"
              title={t.modelButtonTitle}
              onClick={onOpenSettings}
            >
              <Settings size={14} />
              <span className="selected-file-name">{modelLabel}</span>
            </button>

            <select
              className="select compact-select"
              value={reasoningLevel}
              onChange={(event) => setReasoningLevel(event.target.value as ReasoningLevel)}
            >
              <option value="fast">{t.reasoningFast}</option>
              <option value="balanced">{t.reasoningBalanced}</option>
              <option value="deep">{t.reasoningDeep}</option>
            </select>

            <label className="check-row compact-check" title={t.strictCitationsHint}>
              <input
                type="checkbox"
                checked={strictCitations}
                onChange={(event) => setStrictCitations(event.target.checked)}
              />
              <span>{t.strictCitationsLabel}</span>
            </label>

            <input
              ref={fileRef}
              type="file"
              accept="application/pdf,.pdf"
              hidden
              onChange={(event) => handleComposerUpload(event.target.files)}
            />

            <div className="composer-actions">
              <button
                type="button"
                className="icon-button secondary-button"
                title={t.uploadQuickTitle}
                aria-label={t.uploadQuickTitle}
                onClick={() => fileRef.current?.click()}
                disabled={uploading}
              >
                {uploading ? <Loader2 size={15} className="spin" /> : <FileUp size={15} />}
              </button>

              {loading ? (
                <button
                  type="button"
                  className="danger-button"
                  onClick={stopGeneration}
                >
                  <Square size={13} />
                  {t.stopGenerating}
                </button>
              ) : null}

              <button
                type="submit"
                className="primary-button send-button"
                disabled={!paper || loading || loadingHistory || !message.trim()}
              >
                {loading ? <Loader2 size={15} className="spin" /> : <Send size={15} />}
                {t.sendButton}
              </button>
            </div>
          </div>
        </form>
      </div>
    </main>
  );
}

/**
 * Safe lightweight renderer for paragraphs, numbered/bulleted lists, bold spans,
 * inline code, and clickable `[p.2]` / `[Page 2]` page citation pills.
 */
function FormattedAnswer({
  text,
  citations,
  onCitationSelected,
}: {
  text: string;
  citations: Citation[];
  onCitationSelected: (citation: Citation) => void;
}) {
  const lines = text.split(/\r?\n/);
  const blocks: ReactNode[] = [];
  let listItems: { ordered: boolean; content: string }[] = [];

  function flushList(keyPrefix: string) {
    if (!listItems.length) return;
    const isOrdered = listItems[0].ordered;
    const items = listItems.map((entry, idx) => (
      <li key={`${keyPrefix}-li-${idx}`}>{renderInline(entry.content, citations, onCitationSelected)}</li>
    ));
    blocks.push(
      isOrdered ? (
        <ol className="answer-list" key={`${keyPrefix}-ol`}>
          {items}
        </ol>
      ) : (
        <ul className="answer-list" key={`${keyPrefix}-ul`}>
          {items}
        </ul>
      )
    );
    listItems = [];
  }

  lines.forEach((line, idx) => {
    const trimmed = line.trim();
    if (!trimmed) {
      flushList(`b-${idx}`);
      return;
    }
    const orderedMatch = trimmed.match(/^\d+\.\s+(.*)$/);
    if (orderedMatch) {
      if (listItems.length && !listItems[0].ordered) flushList(`b-${idx}`);
      listItems.push({ ordered: true, content: orderedMatch[1] });
      return;
    }
    const bulletMatch = trimmed.match(/^[-*•]\s+(.*)$/);
    if (bulletMatch) {
      if (listItems.length && listItems[0].ordered) flushList(`b-${idx}`);
      listItems.push({ ordered: false, content: bulletMatch[1] });
      return;
    }
    flushList(`b-${idx}`);
    blocks.push(
      <p className="answer-paragraph" key={`p-${idx}`}>
        {renderInline(trimmed, citations, onCitationSelected)}
      </p>
    );
  });

  flushList("end");

  return <>{blocks}</>;
}

const INLINE_TOKEN_REGEX = /(\*\*.+?\*\*|`[^`]+`|\[(?:p\.?\s*\d+|Page\s+\d+)\])/gi;

function renderInline(text: string, citations: Citation[], onCitationSelected: (citation: Citation) => void): ReactNode[] {
  const parts = text.split(INLINE_TOKEN_REGEX);
  return parts.map((part, idx) => {
    if (!part) return null;
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return <strong key={idx}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return (
        <code className="inline-code" key={idx}>
          {part.slice(1, -1)}
        </code>
      );
    }
    const citationMatch = part.match(/^\[(?:p\.?\s*|Page\s+)(\d+)\]$/i);
    if (citationMatch) {
      const pageNum = Number(citationMatch[1]);
      const citation = citations.find((item) => item.page_number === pageNum);
      if (citation && pageNum >= 1) {
        return (
          <button
            type="button"
            key={idx}
            className="inline-citation-btn"
            onClick={() => onCitationSelected(citation)}
            title={`Jump to PDF page ${pageNum}`}
          >
            <Target size={10} />
            p.{pageNum}
          </button>
        );
      }
    }
    return <span key={idx}>{part}</span>;
  });
}

function trim(text: string, max: number) {
  return text.length <= max ? text : `${text.slice(0, max - 3)}...`;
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
