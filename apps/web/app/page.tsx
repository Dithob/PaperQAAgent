"use client";

import {
  AlertCircle,
  BookOpen,
  CheckCircle2,
  Database,
  FileText,
  Globe,
  Info,
  MessageSquare,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightClose,
  PanelRightOpen,
  Settings,
} from "lucide-react";
import type { CSSProperties, PointerEvent as ReactPointerEvent } from "react";
import { useCallback, useState } from "react";
import { AgentChat } from "../components/AgentChat";
import { PdfReader } from "../components/PdfReader";
import { SearchPanel } from "../components/SearchPanel";
import { SettingsPanel } from "../components/SettingsPanel";
import { formatParseStatus, useI18n } from "../lib/i18n";
import type { Citation, LLMConfig, PaperDetail } from "../lib/types";

export type NoticeTone = "info" | "success" | "warn" | "error";

type MobilePane = "library" | "agent" | "reader";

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

export default function Home() {
  const { locale, toggleLocale, t } = useI18n();
  const [paper, setPaper] = useState<PaperDetail | null>(null);
  const [recentPapers, setRecentPapers] = useState<PaperDetail[]>([]);
  const [notice, setNotice] = useState<{ text: string; tone: NoticeTone }>({
    text: "Ready",
    tone: "info",
  });
  const [pageNumber, setPageNumber] = useState(1);
  const [activeCitation, setActiveCitation] = useState<Citation | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [llmConfig, setLlmConfig] = useState<LLMConfig | null>(null);
  const [libraryOpen, setLibraryOpen] = useState(true);
  const [libraryWidth, setLibraryWidth] = useState(332);
  const [readerOpen, setReaderOpen] = useState(true);
  const [readerWidth, setReaderWidth] = useState(540);
  const [resizingPane, setResizingPane] = useState<"library" | "reader" | null>(null);
  const [mobilePane, setMobilePane] = useState<MobilePane>("agent");

  const pushNotice = useCallback((message: string, explicitTone?: NoticeTone) => {
    setNotice({
      text: message,
      tone: explicitTone || inferNoticeTone(message),
    });
  }, []);

  const selectPaper = useCallback((nextPaper: PaperDetail) => {
    setPaper(nextPaper);
    setRecentPapers((current) => {
      const filtered = current.filter((item) => item.id !== nextPaper.id);
      return [nextPaper, ...filtered].slice(0, 8);
    });
    setActiveCitation(null);
    setPageNumber(1);
  }, []);

  function resizeLibrary(clientX: number) {
    const viewportWidth = window.innerWidth || 1440;
    const maxWidth = Math.min(520, Math.max(280, viewportWidth - (readerOpen ? readerWidth : 0) - 500));
    const nextWidth = Math.min(maxWidth, Math.max(272, clientX));
    setLibraryWidth(nextWidth);
  }

  function resizeReader(clientX: number) {
    const viewportWidth = window.innerWidth || 1440;
    const maxWidth = Math.min(920, Math.max(360, viewportWidth - (libraryOpen ? libraryWidth : 0) - 500));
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

  return (
    <div className={`workspace ${resizingPane ? "resizing" : ""}`}>
      <header className="topbar">
        <div className="topbar-left">
          <div className="brand">
            <div className="brand-mark">
              <Database size={16} />
            </div>
            <span>PaperQAAgent</span>
            <span className="brand-version">1.0</span>
          </div>
          <div className="topbar-divider pane-toggle-desktop" />
          <button
            type="button"
            className={`icon-button secondary-button pane-toggle-desktop ${libraryOpen ? "active-toggle" : ""}`}
            title={libraryOpen ? "Hide paper library" : "Show paper library"}
            aria-label={libraryOpen ? "Hide paper library" : "Show paper library"}
            onClick={() => setLibraryOpen((current) => !current)}
          >
            {libraryOpen ? <PanelLeftClose size={16} /> : <PanelLeftOpen size={16} />}
          </button>
        </div>

        <div className="topbar-center">
          {paper ? (
            <div className="topbar-paper-pill" title={paper.title}>
              <FileText size={14} />
              <span className="topbar-paper-title">{paper.title}</span>
              <span className="topbar-paper-meta">
                {(paper.pages || []).length} {t.pagesUnit} · {paper.chunks_count || 0} {t.chunksUnit}
              </span>
              <span className={`status-badge ${paper.parse_status}`}>
                {formatParseStatus(paper.parse_status, t)}
              </span>
            </div>
          ) : (
            <span className="topbar-subtitle">{t.workspaceSubtitle}</span>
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
            <Settings size={16} />
          </button>
          <button
            type="button"
            className={`icon-button secondary-button pane-toggle-desktop ${readerOpen ? "active-toggle" : ""}`}
            title={readerOpen ? "Hide PDF reader" : "Show PDF reader"}
            aria-label={readerOpen ? "Hide PDF reader" : "Show PDF reader"}
            onClick={() => setReaderOpen((current) => !current)}
          >
            {readerOpen ? <PanelRightClose size={16} /> : <PanelRightOpen size={16} />}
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
            selectedPaper={paper}
            recentPapers={recentPapers}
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
          key={paper?.id}
          paper={paper}
          llmConfig={llmConfig}
          activeCitationId={activeCitation?.chunk_id || null}
          onCitationSelected={(citation, reveal = true) => {
            const page = citation?.page_number;
            if (!page || !Number.isSafeInteger(page) || page < 1 || page > (paper?.pages.length ?? 0)) {
              setActiveCitation(null);
              return;
            }
            setActiveCitation(citation);
            setPageNumber(page);
            if (reveal) {
              setReaderOpen(true);
              setMobilePane("reader");
            }
          }}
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
          <PdfReader
            key={paper?.id}
            pageNumber={pageNumber}
            setPageNumber={setPageNumber}
            paper={paper}
            activeCitation={
              activeCitation
                ? {
                    chunkId: activeCitation.chunk_id,
                    pageNumber: activeCitation.page_number,
                    bbox: activeCitation.bbox,
                  }
                : null
            }
          />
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
