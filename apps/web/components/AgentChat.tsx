"use client";

import {
  Brain,
  Check,
  CheckCircle2,
  Copy,
  FileUp,
  Loader2,
  MessageSquarePlus,
  Send,
  Settings,
  ShieldCheck,
  Pause, Play, Square,
  Target,
  Table2,
} from "lucide-react";
import { FormEvent, KeyboardEvent, useEffect, useEffectEvent, useLayoutEffect, useRef, useState } from "react";
import { controlRun, latestRun, subscribeRun, listAgentMessages, listAgentSessions, streamAgentChat, uploadPaper } from "../lib/api";
import type { Projects } from "../lib/useProjects";
import { FormattedAnswer } from "./FormattedAnswer";
import { MemoryPanel, useMemoryEnabled } from "./MemoryPanel";
import { applyAgentEvent, finishTurn } from "../lib/agentRun";
import { RunProgress } from "./RunProgress";
import { formatParseStatus, useI18n } from "../lib/i18n";
import type {
  AgentSession, AgentChatEvent, AgentChatRequest, RunTarget,
  ChatMessage,
  MemorySourceRef,
  Citation,
  LLMConfig,
  PaperDetail,
  ReasoningLevel,
} from "../lib/types";
import { FormatPepperBadge, PepperIcon, PurperMark, SpiceMeter } from "./PurperLogo";

const MULTI_FORMAT_ACCEPT =
  ".pdf,.docx,.md,.markdown,.txt,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/markdown,text/plain";

function pendingAnswer(): ChatMessage {
  return { role: "assistant", content: "", steps: [], pending: true, streaming: true };
}

function rememberSession(scope: string, id: string) {
  try { sessionStorage.setItem("purper.session." + scope, id); } catch { /* optional */ }
}

type Props = {
  workspace: Projects;
  paper: PaperDetail | null;
  llmConfig: LLMConfig | null;
  activeCitationId?: string | null;
  onCitationSelected: (citation: Citation | null, reveal?: boolean) => void;
  onCitationsChange?: (citations: Citation[]) => void;
  onPaperSelected: (paper: PaperDetail) => void;
  onOpenSettings: () => void;
  onNotice: (message: string, tone?: "error") => void;
};

export function AgentChat({
  workspace,
  paper,
  llmConfig,
  activeCitationId,
  onCitationSelected,
  onCitationsChange,
  onPaperSelected,
  onOpenSettings,
  onNotice,
}: Props) {
  const { locale, t } = useI18n();
  const { project, selected } = workspace;
  const projectMode = Boolean(project);
  const ready = project ? selected.length > 0 && !workspace.busy : Boolean(paper);
  const [memoryOpen, setMemoryOpen] = useState<boolean | MemorySourceRef>(false);
  const memoryEnabled = useMemoryEnabled();
  const zh = locale === "zh";
  const [message, setMessage] = useState("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [sessions, setSessions] = useState<AgentSession[]>([]);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [pendingSession, setPendingSession] = useState<string | null>(project || paper ? "" : null);
  const loadingHistory = pendingSession !== null;
  const requests = useRef({ history: 0, list: 0 });
  const [reasoningLevel, setReasoningLevel] = useState<ReasoningLevel>("balanced");
  const [strictCitations, setStrictCitations] = useState(true);
  const [loading, setLoading] = useState(false);
  const [target, setTarget] = useState<RunTarget | null>(null);
  const [controlling, setControlling] = useState(false);
  const paused = Boolean(messages.at(-1)?.paused);
  const canAsk = ready && !paused && !controlling;
  const [uploading, setUploading] = useState(false);
  const [copiedIndex, setCopiedIndex] = useState<number | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);
  const messagesContainerRef = useRef<HTMLDivElement | null>(null);
  const activeRequestRef = useRef<AbortController | null>(null);
  const paperId = project?.id || paper?.id || null;
  const selectAnswerCitation = useRef(onCitationSelected);
  useLayoutEffect(() => {
    selectAnswerCitation.current = onCitationSelected;
  }, [onCitationSelected]);

  useEffect(() => {
    const container = messagesContainerRef.current;
    if (!container) return;
    container.scrollTop = container.scrollHeight;
  }, [messages, loadingHistory]);

  useEffect(() => {
    if (!onCitationsChange) return;
    const seen = new Set<string>();
    const collected: Citation[] = [];
    for (let i = messages.length - 1; i >= 0; i--) {
      const msg = messages[i];
      if (msg.role === "assistant" && msg.citations?.length) {
        for (const c of msg.citations) {
          if (!seen.has(c.chunk_id)) {
            seen.add(c.chunk_id);
            collected.push(c);
          }
        }
      }
    }
    onCitationsChange(collected);
  }, [messages, onCitationsChange]);

  function runScope(id: string) {
    return project ? { session_id: id, project_id: project.id } : { session_id: id, paper_id: paper!.id };
  }

  async function switchSession(nextSessionId: string) {
    if (!paperId || loading) return;
    if (!nextSessionId) return startNewSession();
    const request = ++requests.current.history;
    setPendingSession(nextSessionId);
    try {
      const history = await listAgentMessages(nextSessionId, paperId, projectMode);
      const last = history.at(-1);
      const run = last?.role === "user" ? await latestRun(runScope(nextSessionId)) : null;
      if (request !== requests.current.history) return;
      // Commit the send target and its history together, only after a successful load.
      if (project) {
        const order = last?.document_ids ?? history[0]?.document_ids;
        if (order) {
          const live = order.filter(id => workspace.documents.some(d => d.id === id));
          workspace.setIds(live.length === order.length ? live : []);
          if (live.length !== order.length) onNotice(locale === "zh" ? "部分原文已移除，请重新勾选范围。" : "Sources removed. Select documents again.", "error");
        }
      }
      setSessionId(nextSessionId);
      rememberSession(paperId, nextSessionId);
      setTarget(null);
      if (run && run.user_message_id === last?.id) {
        setMessages([...history, pendingAnswer()]);
        void watch(history.length, { ...runScope(nextSessionId), run_id: run.run_id });
      } else {
        setMessages(history);
      }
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
    setTarget(null);
    if (paperId) rememberSession(paperId, "");
    setMessages([]);
    setCopiedIndex(null);
    onCitationSelected(null);
    onNotice(t.newSessionNotice);
  }

  async function sendQuestion(rawQuestion: string) {
    const clean = rawQuestion.trim();
    if (!canAsk || !paperId) {
      onNotice(t.needPaperNotice);
      return;
    }
    if (paper && paper.parse_status !== "ready") {
      onNotice(t.paperNotReadyNotice(paper.parse_status));
      return;
    }
    if (!clean || loading || loadingHistory || activeRequestRef.current) return;

    setMessage("");
    onNotice(zh ? "正在处理本轮任务" : "Working on your request");
    setMessages(current => [...current, { role: "user", content: clean }, pendingAnswer()]);
    await watch(messages.length + 1, null, {
      memory_enabled: memoryEnabled,
      session_id: sessionId,
      paper_id: paper?.id,
      project_id: project?.id,
      message: clean,
      scope: project ? { mode: "selected_documents", document_ids: selected.map(doc => doc.id) } : "current_paper",
      reasoning_level: reasoningLevel,
      strict_citations: projectMode || strictCitations,
      llm_config: llmConfig || undefined,
      stream: true,
    });
  }

  async function watch(index: number, existing: RunTarget | null, question?: AgentChatRequest) {
    if (!paperId) return;
    const scopeId = paperId;
    let run = existing;
    let cursor = 0;
    let attempts = 0;
    const controller = new AbortController();
    activeRequestRef.current = controller;
    setTarget(run);
    setLoading(true);

    function receive(event: AgentChatEvent) {
      if (controller.signal.aborted) return;
      if (event.session_id && event.run_id && !run) {
        run = { ...runScope(event.session_id), run_id: event.run_id };
        setTarget(run);
        setSessionId(event.session_id);
        rememberSession(scopeId, event.session_id);
      }
      if (event.sequence) cursor = event.sequence;
      attempts = 0;
      updatePending(index, item => event.event === "cancelled"
        ? finishTurn(item, "cancelled", t.cancelledMessage)
        : applyAgentEvent({ ...item, reconnecting: false }, event));
      if (event.event === "error") onNotice(String(event.payload.message || "Agent failed."), "error");
      if (event.event === "cancelled") onNotice(t.cancelledMessage);
      if (event.event === "paused") onNotice(zh ? "任务已暂停" : "Task paused");
      if (event.event === "final") {
        const citations = event.payload.citations as Citation[] | undefined;
        selectAnswerCitation.current(citations?.[0] ?? null, false);
        onNotice(zh ? "已完成本轮任务" : "Request complete");
      }
    }

    try {
      // A reconnect must never submit the original question again.
      while (!controller.signal.aborted) {
        try {
          if (run) await subscribeRun(run, receive, controller.signal, cursor);
          else if (question) await streamAgentChat(question, receive, controller.signal);
          break;
        } catch (error) {
          if (!run || controller.signal.aborted || ++attempts > 15) throw error;
          updatePending(index, item => ({ ...item, content: "", reconnecting: true }));
          await new Promise(resolve => setTimeout(resolve, Math.min(4000, 500 * attempts)));
        }
      }
      if (!controller.signal.aborted) {
        const request = ++requests.current.list;
        listAgentSessions(scopeId, projectMode)
          .then(updated => {
            if (request === requests.current.list) setSessions(updated);
          })
          .catch(() => undefined);
      }
    } catch (error) {
      if (controller.signal.aborted) return;
      const detail = error instanceof Error ? error.message : "Agent request failed.";
      onNotice(detail, "error");
      updatePending(index, item => finishTurn(item, "error", detail));
    } finally {
      if (activeRequestRef.current === controller) {
        activeRequestRef.current = null;
        setLoading(false);
      }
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
      if (canAsk && !loading && message.trim()) {
        void sendQuestion(message);
      }
    }
  }

  async function changeRun(action: "pause" | "cancel" | "resume") {
    if (controlling) return;
    const index = messages.length - 1;
    if (!target) {
      activeRequestRef.current?.abort();
      updatePending(index, item => finishTurn(item, "cancelled", t.cancelledMessage));
      onNotice(t.cancelledMessage);
      return;
    }
    const ticket = requests.current.history;
    setControlling(true);
    try {
      await controlRun(target, action, llmConfig);
      // Active streams deliver their own terminal event. Paused streams have closed.
      if (paused && ticket === requests.current.history) {
        updatePending(index, pendingAnswer);
        void watch(index, target);
      }
    } catch (error) {
      onNotice(error instanceof Error ? error.message : "Task unavailable", "error");
    } finally {
      setControlling(false);
    }
  }

  function updatePending(index: number, update: (item: ChatMessage) => ChatMessage) {
    setMessages((current) =>
      current.map((item, itemIndex) => (itemIndex === index ? update(item) : item))
    );
  }

  const restoreSession = useEffectEvent((first?: AgentSession) => {
    if (first) void switchSession(first.id);
    else setPendingSession(null);
  });
  const reportHistoryFailure = useEffectEvent(() => onNotice(t.historyFailed));

  useEffect(() => {
    if (!paperId) return;
    const counters = requests.current;
    const request = ++counters.history;
    listAgentSessions(paperId, projectMode)
      .then((loadedSessions) => {
        if (request !== counters.history) return;
        setSessions(loadedSessions);
        let saved: string | null = null;
        try { saved = sessionStorage.getItem("purper.session." + paperId); } catch { /* optional */ }
        restoreSession(loadedSessions.find(item => item.id === saved) ?? loadedSessions[0]);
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
  }, [paperId, projectMode]);

  async function handleComposerUpload(files: FileList | null) {
    if (project && files?.length) {
      await workspace.uploadBatch(Array.from(files), locale === "zh");
      if (fileRef.current) fileRef.current.value = "";
      return;
    }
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

  let questionCounter = 0;

  return (
    <main className="pane agent-pane">
      <div className="agent-thread">
        <div className="agent-header">
          <div className="agent-header-main">
            <p className="section-title dossier-eyebrow">
              <PepperIcon size={12} tone="purper" />
              <span>{t.agentEyebrow}</span>
            </p>
            <div className="dossier-title-row">
              {paper ? <FormatPepperBadge format={paper.doc_format || "pdf"} /> : null}
              <h1 title={project?.name || paper?.title || undefined}>
                {project?.name || paper?.title || t.agentEmptyPaperTitle}
              </h1>
            </div>
          </div>
          <div className="agent-header-actions">
            {paperId && sessions.length > 0 ? (
              <select
                className="select session-select"
                value={selectedId}
                onChange={(event) => void switchSession(event.target.value)}
                title={t.sessionHistoryLabel}
                disabled={loading || controlling}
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

            {paperId && (messages.length > 0 || pendingSession) ? (
              <button
                type="button"
                className="secondary-button new-chat-btn"
                onClick={startNewSession}
                disabled={loading || controlling}
              >
                <MessageSquarePlus size={14} />
                {t.newSessionButton}
              </button>
            ) : null}

            <span className={`status-badge ${paper?.parse_status || ""}`}>
              <CheckCircle2 size={13} />
              {project ? selected.length + (locale === "zh" ? " 篇" : " selected") : formatParseStatus(paper?.parse_status, t)}
            </span>
          </div>
        </div>

        <div className="agent-messages" ref={messagesContainerRef} aria-busy={loadingHistory}>
          {loadingHistory ? (
            <div className="small-muted dossier-center-status" role="status">{t.loadingHistory}</div>
          ) : messages.length === 0 ? (
            project ? (
              <div className="agent-onboarding">
                <div className="onboarding-hero">
                  <h2>{locale === "zh" ? "跨文档研究" : "Research across documents"}</h2>
                  <p>{locale === "zh" ? "从文档库勾选论文，按 D1、D2 或“第二篇”追问。点击引用可查阅原文。" : "Select papers in the library. Follow up by number, then open any citation."}</p>
                  {selected.length > 0 && <button className="starter-chip" disabled={!canAsk}
                    onClick={() => void sendQuestion(locale === "zh" ? "对比所选论文的方法、数据集、实验结果和局限性" : "Compare methods, datasets, results and limitations")}>
                    {locale === "zh" ? "对比方法、数据集、实验结果和局限性" : "Compare methods, datasets, results and limitations"}
                  </button>}
                </div>
              </div>
            ) : !paper ? (
              <div className="agent-onboarding">
                <div className="onboarding-hero">
                  <div className="onboarding-eyebrow-pill">
                    <PepperIcon size={13} tone="purper" />
                    <span>PURPLE PEPPER FOR DOCUMENTS</span>
                  </div>
                  <div className="onboarding-title-row">
                    <div className="onboarding-mark-frame">
                      <PurperMark size={50} />
                    </div>
                    <div>
                      <h2>{t.emptyNoPaperHeading}</h2>
                      <p>{t.emptyNoPaperDesc}</p>
                    </div>
                  </div>
                  <div className="onboarding-formats-strip">
                    <FormatPepperBadge format="pdf" suffix="p.X · BBox" />
                    <FormatPepperBadge format="docx" suffix="¶Y · Table" />
                    <FormatPepperBadge format="markdown" suffix="Lstart–end" />
                    <FormatPepperBadge format="txt" suffix="Lines" />
                  </div>
                  <div className="workflow-steps-grid">
                    <div className="workflow-step-card">
                      <span className="step-num-tag">01</span>
                      <div className="workflow-step-title">{t.emptyNoPaperStep1Title}</div>
                      <div className="workflow-step-desc">{t.emptyNoPaperStep1Desc}</div>
                    </div>
                    <div className="workflow-step-card">
                      <span className="step-num-tag">02</span>
                      <div className="workflow-step-title">{t.emptyNoPaperStep2Title}</div>
                      <div className="workflow-step-desc">{t.emptyNoPaperStep2Desc}</div>
                    </div>
                    <div className="workflow-step-card">
                      <span className="step-num-tag">03</span>
                      <div className="workflow-step-title">{t.emptyNoPaperStep3Title}</div>
                      <div className="workflow-step-desc">{t.emptyNoPaperStep3Desc}</div>
                    </div>
                  </div>
                  <div className="onboarding-cta-row">
                    <button
                      type="button"
                      className="primary-button"
                      onClick={() => fileRef.current?.click()}
                      disabled={uploading || workspace.busy}
                    >
                      {uploading || workspace.busy ? <Loader2 size={15} className="spin" /> : <FileUp size={15} />}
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
                      <PepperIcon size={22} tone="purper" />
                    </div>
                    <div>
                      <h2>{t.emptyReadyHeading}</h2>
                      <p>{t.emptyReadyDesc}</p>
                    </div>
                  </div>
                  <div className="starter-grid">
                    {((paper.doc_format || "pdf") === "pdf"
                      ? t.starterPrompts
                      : t.docStarterPrompts
                    ).map((item) => (
                      <button
                        type="button"
                        key={item.prompt}
                        className="starter-chip"
                        disabled={paper.parse_status !== "ready" || loading}
                        onClick={() => void sendQuestion(item.prompt)}
                      >
                        <span className="starter-chip-label">
                          <PepperIcon size={12} tone="purper" />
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

          {!loadingHistory && messages.map((item, index) => {
            const qNum = item.role === "user" ? ++questionCounter : questionCounter;
            return (
              <article className={`message agent-message ${item.role}`} key={`${item.role}-${index}`}>
                <div className="message-header">
                  <div className="message-author">
                    {item.role === "user" ? (
                      <>
                        <span className="inquiry-index-badge">
                          Q·{String(qNum).padStart(2, "0")}
                        </span>
                        <span>{t.roleUser}</span>
                      </>
                    ) : (
                      <>
                        <span className="author-avatar">
                          <PurperMark size={19} tile={false} />
                        </span>
                        <span>{t.roleAgent}</span>
                      </>
                    )}
                  </div>

                  <div className="message-badges">
                    {item.role === "assistant" && typeof item.confidence === "number" ? (
                      <span className="meta-tag coverage">
                        {project && item.target_ids?.length
                          ? (zh ? "已引用文档 " : "Documents cited ") +
                            new Set(item.citations?.map(c => c.document_id).filter(Boolean)).size + "/" + item.target_ids.length
                          : t.coverageLabel((item.confidence * 100).toFixed(0))}
                      </span>
                    ) : null}
                    {item.role === "assistant" && item.model ? (
                      <span className="meta-tag mono-tag">
                        {item.provider || "llm"}/{item.model}
                      </span>
                    ) : null}
                    {item.corrected ? (
                      <span className="status-badge corrected" title={t.correctedTooltip}>
                        {t.correctedBadge}
                      </span>
                    ) : null}
                    {item.role === "assistant" && index === messages.length - 1 && Boolean(item.citations?.length) &&
                      !item.content.startsWith("| 文档 |") && !item.content.startsWith("| # |") && !item.pending ? (
                      <button
                        type="button"
                        className="ghost-button format-previous"
                        onClick={() => void sendQuestion(t.formatPrevious)}
                        disabled={loading || controlling}
                        title={t.formatPrevious}
                      >
                        <Table2 size={13} />
                        {t.formatButton}
                      </button>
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

                {item.memoryRead || item.memorySaved || item.memoryPending || item.memoryUnavailable ? (
                  <button className="memory-summary" onClick={() => setMemoryOpen(true)} disabled={loading || controlling}>
                    <Brain size={13}/>
                    {[
                      item.memoryRead && (zh ? "参考记忆 " : "Recalled ") + item.memoryRead,
                      item.memorySaved && (zh ? "已记录 " : "Saved ") + item.memorySaved,
                      item.memoryPending && (zh ? "待确认 " : "Pending ") + item.memoryPending,
                      item.memoryUnavailable && (zh ? "记忆暂不可用" : "Memory unavailable"),
                    ].filter(Boolean).join(" · ")}
                  </button>
                ) : null}
                {(item.paused || item.reconnecting || item.recovered !== undefined) && (
                  <div className="small-muted run-recovery" role="status">
                    {item.reconnecting ? (zh ? "正在重新连接任务…" : "Reconnecting…")
                      : item.paused ? (zh ? "已暂停，进度已保存" : "Paused · progress saved")
                      : (zh ? "已从断点继续，复用 " + item.recovered + " 步" : "Resumed · " + item.recovered + " steps reused")}
                    {item.localOnly && (zh ? " · 临时模型配置不可用，后续步骤使用本地证据" : " · Temporary model unavailable, using local evidence")}
                  </div>
                )}
                {item.planning || item.steps?.length ? <RunProgress message={item} /> : null}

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

                {item.pending && !item.content && !item.planning && !item.steps?.length ? (
                  <div className="small-muted" style={{ display: "flex", alignItems: "center", gap: 7 }}>
                    <Loader2 size={14} className="spin" />
                    {t.readingEvidence}
                  </div>
                ) : null}

                {item.citations?.length ? (
                  <div className="evidence-section">
                    <div className="evidence-section-title">
                      <Target size={13} />
                      <span>{t.evidenceSectionLabel(item.citations.length)}</span>
                      {item.id && sessionId && !loadingHistory && (
                        <button className="ghost-button memory-note" disabled={loading || controlling} onClick={() => {
                          if (item.id) setMemoryOpen({source_session_id: sessionId, source_message_id: item.id});
                        }}>
                          <Brain size={13}/>{zh ? "记研究笔记" : "Add research note"}
                        </button>
                      )}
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
                              <span className="evidence-locus-group">
                                <span className="evidence-page-badge">
                                  <Target size={11} />
                                  {citation.document_index && "D" + citation.document_index + " · "}{formatEvidenceBadge(citation)}
                                </span>
                                <span className="evidence-chunk-meta">
                                  {formatEvidenceCoordHint(citation, locale)}
                                </span>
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
                            {citation.document_title && <strong className="source-title">{citation.document_title}</strong>}
                            <div className="evidence-excerpt">{trim(citation.text, 260)}</div>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                ) : null}
              </article>
            );
          })}
        </div>

        <form className="agent-composer" onSubmit={submit}>
          {project && <div className="project-scope" aria-label={locale === "zh" ? "本轮文档" : "Selected documents"}>
            {selected.length ? selected.map((doc, i) =>
              <span key={doc.id} title={doc.title}><b>D{i + 1}</b> {doc.title}</span>
            ) : <span>{locale === "zh" ? "请在文档库勾选项目文档" : "Select documents in the library"}</span>}
          </div>}
          <div className="composer-dock-card">
            <textarea
              className="textarea composer-input"
              value={message}
              onChange={(event) => setMessage(event.target.value)}
              onKeyDown={handleComposerKeyDown}
              placeholder={project ? (locale === "zh" ? "对比所选论文，或追问「第二篇的实验有什么局限？」" : "Compare papers or ask about the second paper…") : paper ? t.composerPlaceholderReady : t.composerPlaceholderNoPaper}
              disabled={loading || paused || loadingHistory}
            />
            <div className="composer-toolbar">
              <button
                type="button"
                className="secondary-button model-button"
                title={t.modelButtonTitle}
                onClick={onOpenSettings}
              >
                <Settings size={13} />
                <span className="selected-file-name">{modelLabel}</span>
              </button>

              <button type="button" className="secondary-button memory-open" disabled={loading || controlling}
                aria-haspopup="dialog" onClick={() => setMemoryOpen(true)}>
                <Brain size={14}/>
                {memoryEnabled ? (zh ? "记忆" : "Memory") : (zh ? "记忆已关" : "Memory off")}
              </button>
              <div className="spice-select-shell">
                <SpiceMeter level={reasoningLevel} />
                <select
                  className="select compact-select spice-select"
                  value={reasoningLevel}
                  onChange={(event) => setReasoningLevel(event.target.value as ReasoningLevel)}
                >
                  <option value="fast">{t.reasoningFast}</option>
                  <option value="balanced">{t.reasoningBalanced}</option>
                  <option value="deep">{t.reasoningDeep}</option>
                </select>
              </div>

              <label
                className={`check-row compact-check shield-toggle ${projectMode || strictCitations ? "active" : ""}`}
                title={project ? (locale === "zh" ? "项目分析始终核对引用来源" : "Project citations are always checked") : t.strictCitationsHint}
              >
                <input
                  type="checkbox"
                  disabled={projectMode}
                  checked={projectMode || strictCitations}
                  onChange={(event) => setStrictCitations(event.target.checked)}
                />
                <ShieldCheck size={13} />
                <span>{t.strictCitationsLabel}</span>
              </label>

              <input
                ref={fileRef}
                multiple={projectMode}
                type="file"
                accept={MULTI_FORMAT_ACCEPT}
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
                  disabled={uploading || workspace.busy}
                >
                  {uploading || workspace.busy ? <Loader2 size={15} className="spin" /> : <FileUp size={15} />}
                </button>

                {target && (loading || paused) && (
                  <button type="button" className="secondary-button run-toggle" disabled={controlling || loadingHistory}
                    onClick={() => void changeRun(paused ? "resume" : "pause")}>
                    {paused ? <Play size={13} /> : <Pause size={13} />}
                    {paused ? (zh ? "继续执行" : "Resume") : (zh ? "暂停" : "Pause")}
                  </button>
                )}
                {loading || paused ? (
                  <button
                    type="button"
                    className="danger-button"
                    disabled={controlling || loadingHistory}
                    onClick={() => void changeRun("cancel")}
                  >
                    <Square size={13} />
                    {t.stopGenerating}
                  </button>
                ) : null}

                <button
                  type="submit"
                  className="primary-button send-button"
                  disabled={!canAsk || loading || loadingHistory || !message.trim()}
                >
                  {loading ? <Loader2 size={14} className="spin" /> : <Send size={14} />}
                  {t.sendButton}
                </button>
              </div>
            </div>
          </div>
        </form>
        {memoryOpen && <MemoryPanel
          local={project ? { project_id: project.id } : { paper_id: paper?.id }}
          source={typeof memoryOpen === "object" ? memoryOpen : undefined}
          name={project?.name || paper?.title}
          close={() => setMemoryOpen(false)}
          reveal={citation => onCitationSelected(citation, true)}
        />}
      </div>
    </main>
  );
}

function formatEvidenceBadge(citation: Citation): string {
  const loc = citation.locator;
  if (!loc || loc.kind === "pdf_bbox") {
    return `Page ${citation.page_number}`;
  }
  if (loc.section) {
    return `${trim(loc.section, 20)} · ${loc.label}`;
  }
  return loc.label;
}

function formatEvidenceCoordHint(citation: Citation, locale: "zh" | "en"): string {
  const loc = citation.locator;
  if (!loc || loc.kind === "pdf_bbox") {
    if (citation.bbox) {
      return `BBox [${Math.round(citation.bbox.x0)}, ${Math.round(citation.bbox.y0)}]`;
    }
    return locale === "zh" ? "PDF 原生页锚点" : "PDF page anchor";
  }
  if (loc.kind === "docx_block") {
    return locale === "zh" ? "OOXML 结构块" : "OOXML block";
  }
  return locale === "zh" ? "源码行区间" : "Source lines";
}

function trim(text: string, max: number) {
  return text.length <= max ? text : `${text.slice(0, max - 3)}...`;
}
