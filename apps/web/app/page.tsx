"use client";

import {
  AlertCircle,
  BookOpen,
  CheckCircle2,
  FileText,
  Globe,
  Info,
  MessageSquare,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightClose,
  PanelRightOpen,
  Settings,
  Sun,
  Target,
} from "lucide-react";
import type { CSSProperties, PointerEvent as ReactPointerEvent } from "react";
import { useCallback, useEffect, useRef, useState } from "react";
import { getPaper, projectSource } from "../lib/api";
import { useProjects } from "../lib/useProjects";
import { AgentChat } from "../components/AgentChat";
import { DocumentViewer } from "../components/DocumentViewer";
import { FormatPepperBadge, PepperIcon, PurperMark } from "../components/PurperLogo";
import { SearchPanel } from "../components/SearchPanel";
import { SettingsPanel } from "../components/SettingsPanel";
import { useI18n } from "../lib/i18n";
import type { Citation, DocumentFormat, LLMConfig, PaperDetail } from "../lib/types";

export type NoticeTone = "info" | "success" | "warn" | "error";

type MobilePane = "library" | "agent" | "reader";
type PurperTheme = "vellum" | "obsidian";

const THEME_STORAGE_KEY = "purper.theme.v2";

function inferNoticeTone(message: string): NoticeTone {
  const lower = message.toLowerCase();
  if (
    lower.includes("fail") ||
    lower.includes("error") ||
    lower.includes("could not") ||
    message.includes("失败") ||
    message.includes("错误") ||
    message.includes("无法") ||
    message.includes("暂不可")
  ) {
    return "error";
  }
  if (
    lower.includes("choose") ||
    lower.includes("please") ||
    lower.includes("stop") ||
    message.includes("请先") ||
    message.includes("已停止")
  ) {
    return "warn";
  }
  if (
    lower.includes("uploaded") ||
    lower.includes("imported") ||
    lower.includes("connected") ||
    lower.includes("ready") ||
    message.includes("已上传") ||
    message.includes("已导入") ||
    message.includes("连接成功")
  ) {
    return "success";
  }
  return "info";
}

function formatProtocolLabel(format: DocumentFormat, locale: "zh" | "en"): string {
  if (format === "docx") return locale === "zh" ? "OOXML 段落与二维表 [¶Y]" : "OOXML Blocks [¶Y]";
  if (format === "markdown") return locale === "zh" ? "源码行区间 [Lstart–end]" : "Line-Span [Lstart–end]";
  if (format === "txt") return locale === "zh" ? "文本行锚点 [Lstart–end]" : "Text Lines [Lstart–end]";
  return locale === "zh" ? "原生画布坐标 [p.X · BBox]" : "Canvas BBox [p.X]";
}

function formatActiveLocator(citation: Citation): string {
  if (citation.locator && citation.locator.kind !== "pdf_bbox") {
    return citation.locator.label;
  }
  return `p.${citation.page_number}`;
}

export default function Home() {
  const { locale, toggleLocale, t } = useI18n();
  const [theme, setTheme] = useState<PurperTheme>("vellum");
  const [chatPaper, setChatPaper] = useState<PaperDetail | null>(null);
  const [recentPapers, setRecentPapers] = useState<PaperDetail[]>([]);
  const [previewId, setPreviewId] = useState<string | null>(null);
  const [source, setSource] = useState<PaperDetail | null>(null);
  const sourceTicket = useRef(0);
  const [notice, setNotice] = useState<{ text: string; tone: NoticeTone }>({
    text: "Ready",
    tone: "info",
  });
  const [pageNumber, setPageNumber] = useState(1);
  const [activeCitation, setActiveCitation] = useState<Citation | null>(null);
  const [sessionCitations, setSessionCitations] = useState<Citation[]>([]);
  const [locateSeq, setLocateSeq] = useState(0);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [llmConfig, setLlmConfig] = useState<LLMConfig | null>(null);
  const [libraryOpen, setLibraryOpen] = useState(true);
  const [libraryWidth, setLibraryWidth] = useState(296);
  const [readerOpen, setReaderOpen] = useState(true);
  const [readerWidth, setReaderWidth] = useState(548);
  const [resizingPane, setResizingPane] = useState<"library" | "reader" | null>(null);
  const [mobilePane, setMobilePane] = useState<MobilePane>("agent");

  useEffect(() => {
    try {
      const saved = window.localStorage.getItem(THEME_STORAGE_KEY);
      if (saved === "obsidian" || saved === "vellum") {
        // eslint-disable-next-line react-hooks/set-state-in-effect
        setTheme(saved);
      }
    } catch {
      // Ignore restricted localStorage environments.
    }
  }, []);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);

  const toggleTheme = useCallback(() => {
    setTheme((prev) => {
      const next = prev === "vellum" ? "obsidian" : "vellum";
      try {
        window.localStorage.setItem(THEME_STORAGE_KEY, next);
      } catch {
        // Ignore storage errors.
      }
      return next;
    });
  }, []);

  const pushNotice = useCallback((message: string, explicitTone?: NoticeTone) => {
    setNotice({
      text: message,
      tone: explicitTone || inferNoticeTone(message),
    });
  }, []);

  const resetReader = useCallback(() => {
    sourceTicket.current++;
    setSource(null);
    setActiveCitation(null);
    setSessionCitations([]);
    setPreviewId(null);
    setPageNumber(1);
  }, []);
  const workspace = useProjects(pushNotice, resetReader);
  const projectId = workspace.project?.id;
  const files = workspace.files;
  const paper = projectId ? source : recentPapers.find(item => item.id === previewId) ?? chatPaper;
  const previewing = paper?.id !== chatPaper?.id;

  const openProjectSource = useCallback(async (documentId: string, citation?: Citation) => {
    if (!projectId) return;
    const ticket = ++sourceTicket.current;
    try {
      const doc = await projectSource(projectId, documentId, citation?.chunk_id);
      if (ticket !== sourceTicket.current) return;
      if (citation && (!citation.page_number || citation.page_number > doc.pages.length)) throw new Error();
      setSource({ ...doc, localFile: files.current.get(doc.id) });
      setActiveCitation(citation ?? null);
      setPageNumber(citation?.page_number ?? 1);
      setLocateSeq(n => n + 1);
      setReaderOpen(true);
      setMobilePane("reader");
    } catch {
      if (ticket === sourceTicket.current) pushNotice(locale === "zh"
        ? "无法定位原文，文档可能已删除、重新索引或暂时不可用。"
        : "Source unavailable. The document may have changed or been removed.", "error");
    }
  }, [projectId, pushNotice, locale, files]);

  useEffect(() => {
    if (projectId || chatPaper) return;
    let id: string | null;
    try { id = sessionStorage.getItem("purper.paper"); } catch { return; }
    if (!id) return;
    let disposed = false;
    getPaper(id).then(restored => {
      if (disposed) return;
      setChatPaper(restored);
      setRecentPapers([restored]);
    }).catch(() => undefined);
    return () => { disposed = true; };
  }, [projectId, chatPaper]);

  function selectPaper(nextPaper: PaperDetail) {
    if (nextPaper.localFile) files.current.set(nextPaper.id, nextPaper.localFile);
    if (projectId) {
      void workspace.include(nextPaper);
      return;
    }
    try { sessionStorage.setItem("purper.paper", nextPaper.id); } catch { /* optional */ }
    setChatPaper(nextPaper);
    setPreviewId(null);
    setRecentPapers((current) => {
      const filtered = current.filter((item) => item.id !== nextPaper.id);
      return [nextPaper, ...filtered].slice(0, 8);
    });
    setActiveCitation(null);
    setSessionCitations([]);
    setPageNumber(1);
  }

  const handleCitationSelected = useCallback(
    (citation: Citation | null, reveal = true) => {
      if (projectId) {
        if (!reveal) return;
        if (citation?.document_id) void openProjectSource(citation.document_id, citation);
        else {
          sourceTicket.current++;
          setActiveCitation(null);
        }
        return;
      }
      // A completed answer must not interrupt someone inspecting a different document.
      if (!reveal && previewing) return;
      const page = citation?.page_number;
      if (!page || !Number.isSafeInteger(page) || page < 1 || page > (chatPaper?.pages.length ?? 0)) {
        setActiveCitation(null);
        return;
      }
      setPreviewId(null);
      setActiveCitation(citation);
      setPageNumber(page);
      setLocateSeq((current) => current + 1);
      if (reveal) {
        setReaderOpen(true);
        setMobilePane("reader");
      }
    },
    [chatPaper?.pages.length, previewing, projectId, openProjectSource]
  );

  function resizeLibrary(clientX: number) {
    const viewportWidth = window.innerWidth || 1440;
    const maxWidth = Math.min(500, Math.max(260, viewportWidth - (readerOpen ? readerWidth : 0) - 460));
    const nextWidth = Math.min(maxWidth, Math.max(252, clientX));
    setLibraryWidth(nextWidth);
  }

  function resizeReader(clientX: number) {
    const viewportWidth = window.innerWidth || 1440;
    const maxWidth = Math.min(920, Math.max(360, viewportWidth - (libraryOpen ? libraryWidth : 0) - 460));
    const nextWidth = Math.min(maxWidth, Math.max(340, viewportWidth - clientX));
    setReaderWidth(nextWidth);
  }

  function startLibraryResize(event: ReactPointerEvent<HTMLDivElement>) {
    if (!libraryOpen) return;
    event.preventDefault();
    event.currentTarget.setPointerCapture(event.pointerId);
    setResizingPane("library");
    resizeLibrary(event.clientX);
  }

  function startReaderResize(event: ReactPointerEvent<HTMLDivElement>) {
    if (!readerOpen) return;
    event.preventDefault();
    event.currentTarget.setPointerCapture(event.pointerId);
    setResizingPane("reader");
    resizeReader(event.clientX);
  }

  function movePaneResize(event: ReactPointerEvent<HTMLDivElement>) {
    if (resizingPane === "library") resizeLibrary(event.clientX);
    if (resizingPane === "reader") resizeReader(event.clientX);
  }

  function stopPaneResize(event: ReactPointerEvent<HTMLDivElement>) {
    if (!resizingPane) return;
    event.currentTarget.releasePointerCapture(event.pointerId);
    setResizingPane(null);
  }

  const gridStyle = {
    "--library-width": `${libraryWidth}px`,
    "--reader-width": `${readerWidth}px`,
  } as CSSProperties;

  const NoticeIcon =
    notice.tone === "error"
      ? AlertCircle
      : notice.tone === "success"
        ? CheckCircle2
        : Info;

  const docFormat: DocumentFormat = paper?.doc_format || "pdf";

  return (
    <div className={`workspace ${resizingPane ? "resizing" : ""}`}>
      <header className="topbar">
        <div className="topbar-left">
          <div className="brand">
            <div className="brand-mark">
              <PurperMark size={30} />
            </div>
            <div className="brand-text-stack">
              <span className="brand-name-row">
                <span className="brand-wordmark">Purper</span>
                <span className="brand-version">2.0</span>
              </span>
              <span className="brand-kicker">PURPLE PEPPER</span>
            </div>
          </div>
          <div className="topbar-divider pane-toggle-desktop" />
          <button
            type="button"
            className={`icon-button secondary-button pane-toggle-desktop ${libraryOpen ? "active-toggle" : ""}`}
            title={libraryOpen ? "Hide paper library" : "Show paper library"}
            aria-label={libraryOpen ? "Hide paper library" : "Show paper library"}
            onClick={() => setLibraryOpen((current) => !current)}
          >
            {libraryOpen ? <PanelLeftClose size={15} /> : <PanelLeftOpen size={15} />}
          </button>
        </div>

        <div className="topbar-center">
          {paper ? (
            <div className="topbar-paper-pill" title={paper.title}>
              <FormatPepperBadge format={docFormat} />
              <span className="topbar-protocol-text">
                {formatProtocolLabel(docFormat, locale)}
              </span>
              <span className="topbar-dot" aria-hidden="true">·</span>
              <span className="topbar-paper-meta">
                {(paper.pages || []).length}{" "}
                {docFormat === "pdf" ? t.pagesUnit : t.sectionsUnit} /{" "}
                {paper.chunks_count || 0} {t.chunksUnit}
              </span>
              {activeCitation ? (
                <span className="topbar-active-locus">
                  <Target size={11} />
                  {formatActiveLocator(activeCitation)}
                </span>
              ) : null}
            </div>
          ) : (
            <span className="topbar-subtitle">
              <PepperIcon size={13} tone="purper" />
              <span>{t.workspaceSubtitle}</span>
            </span>
          )}

          <nav className="mobile-pane-tabs" aria-label="Workspace panels">
            <button
              type="button"
              className={`mobile-pane-tab ${mobilePane === "library" ? "active" : ""}`}
              onClick={() => setMobilePane("library")}
            >
              <BookOpen size={13} />
              {t.tabLibrary}
            </button>
            <button
              type="button"
              className={`mobile-pane-tab ${mobilePane === "agent" ? "active" : ""}`}
              onClick={() => setMobilePane("agent")}
            >
              <MessageSquare size={13} />
              {t.tabAgent}
            </button>
            <button
              type="button"
              className={`mobile-pane-tab ${mobilePane === "reader" ? "active" : ""}`}
              onClick={() => setMobilePane("reader")}
            >
              <FileText size={13} />
              {t.tabReader}
            </button>
          </nav>
        </div>

        <div className="topbar-right status-row">
          <span className={`status-badge notice-pill tone-${notice.tone}`} title={notice.text} role="status">
            <NoticeIcon size={13} />
            <span className="selected-file-name">{notice.text}</span>
          </span>
          <button
            type="button"
            className="icon-button secondary-button theme-switch"
            onClick={toggleTheme}
            title={
              theme === "vellum"
                ? locale === "zh"
                  ? "切换夜椒暗色主题"
                  : "Switch to Night Pepper theme"
                : locale === "zh"
                  ? "切换紫宣浅色主题"
                  : "Switch to Iris Vellum theme"
            }
            aria-label={theme === "vellum" ? "Switch to dark theme" : "Switch to light theme"}
          >
            {theme === "vellum" ? <Moon size={14} /> : <Sun size={14} />}
          </button>
          <button
            type="button"
            className="lang-switch"
            onClick={toggleLocale}
            title={locale === "zh" ? "Switch to English" : "切换为简体中文"}
            aria-label={locale === "zh" ? "Switch to English" : "切换为简体中文"}
          >
            <Globe size={13} />
            {locale === "zh" ? "中 / EN" : "EN / 中"}
          </button>
          <button
            type="button"
            className={`icon-button secondary-button ${llmConfig ? "active-toggle" : ""}`}
            title="LLM settings"
            aria-label="LLM settings"
            onClick={() => setSettingsOpen(true)}
          >
            <Settings size={15} />
          </button>
          <button
            type="button"
            className={`icon-button secondary-button pane-toggle-desktop ${readerOpen ? "active-toggle" : ""}`}
            title={readerOpen ? "Hide PDF reader" : "Show PDF reader"}
            aria-label={readerOpen ? "Hide PDF reader" : "Show PDF reader"}
            onClick={() => setReaderOpen((current) => !current)}
          >
            {readerOpen ? <PanelRightClose size={15} /> : <PanelRightOpen size={15} />}
          </button>
        </div>
      </header>

      <div
        className={[
          "main-grid",
          libraryOpen ? "library-open" : "library-closed",
          readerOpen ? "reader-open" : "reader-closed",
        ].join(" ")}
        style={gridStyle}
        data-mobile-pane={mobilePane}
      >
        <section className="library-pane-wrap">
          <SearchPanel
            workspace={workspace}
            onPreview={openProjectSource}
            selectedPaper={chatPaper}
            recentPapers={recentPapers}
            citations={sessionCitations}
            activeCitationId={activeCitation?.chunk_id || null}
            onCitationSelected={(citation) => handleCitationSelected(citation, true)}
            onPaperSelected={(next) => {
              selectPaper(next);
              setMobilePane("agent");
            }}
            onNotice={pushNotice}
          />
        </section>

        <div
          className={`pane-resizer library-resizer ${libraryOpen ? "open" : "closed"}`}
          onPointerDown={startLibraryResize}
          onPointerMove={movePaneResize}
          onPointerUp={stopPaneResize}
          onPointerCancel={stopPaneResize}
          title={libraryOpen ? "Drag to resize paper library" : undefined}
        />

        <AgentChat
          key={projectId || chatPaper?.id}
          workspace={workspace}
          paper={projectId ? null : chatPaper}
          llmConfig={llmConfig}
          activeCitationId={activeCitation?.chunk_id || null}
          onCitationSelected={handleCitationSelected}
          onCitationsChange={setSessionCitations}
          onPaperSelected={selectPaper}
          onOpenSettings={() => setSettingsOpen(true)}
          onNotice={pushNotice}
        />

        <div
          className={`pane-resizer reader-resizer ${readerOpen ? "open" : "closed"}`}
          onPointerDown={startReaderResize}
          onPointerMove={movePaneResize}
          onPointerUp={stopPaneResize}
          onPointerCancel={stopPaneResize}
          title={readerOpen ? "Drag to resize PDF reader" : undefined}
        />

        <section className="reader-pane-wrap">
          <div className="reader-workspace">
            {workspace.project && workspace.documents.length > 0 && (
              <div className="reader-preview-bar">
                <BookOpen size={14} />
                <select aria-label={t.readOnlyPreview} value={source?.id || ""}
                  onChange={e => void openProjectSource(e.target.value)}>
                  <option disabled value="">{locale === "zh" ? "选择原文或点击回答中的引用" : "Choose a document or click a citation"}</option>
                  {workspace.documents.map(doc => <option key={doc.id} value={doc.id}>{doc.title}</option>)}
                </select>
              </div>
            )}
            {!projectId && recentPapers.length > 1 && (
              <div className="reader-preview-bar">
                <BookOpen size={14} />
                <select
                  aria-label={t.readOnlyPreview}
                  title={t.readOnlyPreview}
                  value={paper?.id}
                  onChange={(event) => {
                    setPreviewId(event.target.value);
                    setPageNumber(1);
                    setActiveCitation(null);
                  }}
                >
                  {recentPapers.map((doc) => <option key={doc.id} value={doc.id}>{doc.title}</option>)}
                </select>
                {previewing && (
                  <button
                    type="button"
                    className="ghost-button"
                    title={t.previewHint}
                    onClick={() => { setPreviewId(null); setPageNumber(1); }}
                  >
                    {t.returnToSource}
                  </button>
                )}
              </div>
            )}
            <DocumentViewer
              key={paper?.id}
              pageNumber={pageNumber}
              setPageNumber={setPageNumber}
              paper={paper}
              activeCitation={activeCitation}
              citedPages={Array.from(new Set(sessionCitations.filter(c => projectId
                ? c.document_id === paper?.id : !previewing).map(c => c.page_number)))}
              locateSeq={locateSeq}
            />
          </div>
        </section>
      </div>

      <SettingsPanel
        open={settingsOpen}
        activeConfig={llmConfig}
        onClose={() => setSettingsOpen(false)}
        onConfigChange={setLlmConfig}
        onNotice={pushNotice}
      />
    </div>
  );
}
