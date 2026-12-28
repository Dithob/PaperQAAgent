"use client";

import {
  BookOpen,
  Download,
  FileCheck2,
  FileText,
  FolderClock,
  Loader2,
  Search,
  Upload,
  X,
} from "lucide-react";
import { DragEvent, FormEvent, useRef, useState } from "react";
import { importPaper, searchPapers, uploadPaper } from "../lib/api";
import { formatParseStatus, useI18n } from "../lib/i18n";
import type { PaperDetail, PaperSearchResult, SourceStatus } from "../lib/types";

type Props = {
  selectedPaper: PaperDetail | null;
  recentPapers: PaperDetail[];
  onPaperSelected: (paper: PaperDetail) => void;
  onNotice: (message: string, tone?: "error") => void;
};

const QUICK_QUERIES = [
  "retrieval augmented generation",
  "citation verification LLM",
  "scientific document QA",
];

export function SearchPanel({ selectedPaper, recentPapers, onPaperSelected, onNotice }: Props) {
  const { t } = useI18n();
  const [query, setQuery] = useState("");
  const [source, setSource] = useState("all");
  const [yearFrom, setYearFrom] = useState("");
  const [yearTo, setYearTo] = useState("");
  const [hasPdf, setHasPdf] = useState(false);
  const [results, setResults] = useState<PaperSearchResult[]>([]);
  const [sourceStatuses, setSourceStatuses] = useState<SourceStatus[]>([]);
  const [searching, setSearching] = useState(false);
  const [importingKey, setImportingKey] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadTitle, setUploadTitle] = useState("");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const fileRef = useRef<HTMLInputElement | null>(null);
  const searchRequest = useRef(0);

  async function runSearch(searchTerm: string) {
    const clean = searchTerm.trim();
    if (clean.length < 2) return;
    const request = ++searchRequest.current;
    setSearching(true);
    setResults([]);
    setSourceStatuses([]);
    try {
      const payload = await searchPapers({
        q: clean,
        source,
        yearFrom,
        yearTo,
        hasPdf: hasPdf || undefined,
      });
      if (request !== searchRequest.current) return;
      setResults(payload.results);
      setSourceStatuses(payload.sources_status);
      onNotice(t.searchFoundNotice(payload.results.length));
    } catch (error) {
      if (request === searchRequest.current) {
        onNotice(error instanceof Error ? error.message : t.searchFailedNotice, "error");
      }
    } finally {
      if (request === searchRequest.current) setSearching(false);
    }
  }

  async function submitSearch(event: FormEvent) {
    event.preventDefault();
    await runSearch(query);
  }

  async function handleImport(result: PaperSearchResult, key: string) {
    setImportingKey(key);
    try {
      const paper = await importPaper(result);
      onPaperSelected(paper);
      onNotice(
        paper.parse_status === "ready"
          ? t.importedReadyNotice
          : t.importedStatusNotice(paper.parse_status)
      );
    } catch (error) {
      onNotice(error instanceof Error ? error.message : "Import failed.", "error");
    } finally {
      setImportingKey(null);
    }
  }

  function pickFile(file: File | null | undefined) {
    if (!file) return;
    setSelectedFile(file);
  }

  function clearSelectedFile() {
    setSelectedFile(null);
    if (fileRef.current) fileRef.current.value = "";
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragOver(false);
    const file = event.dataTransfer.files?.[0];
    if (file) pickFile(file);
  }

  async function handleUpload(event: FormEvent) {
    event.preventDefault();
    const file = selectedFile || fileRef.current?.files?.[0];
    if (!file) {
      onNotice(t.choosePdfFirst);
      return;
    }
    setUploading(true);
    try {
      const form = new FormData();
      form.set("file", file);
      if (uploadTitle.trim()) form.set("title", uploadTitle.trim());
      form.set("parse_immediately", "true");
      const paper = await uploadPaper(form);
      onPaperSelected(paper);
      setUploadTitle("");
      clearSelectedFile();
      onNotice(t.uploadedReadyNotice);
    } catch (error) {
      onNotice(error instanceof Error ? error.message : "Upload failed.", "error");
    } finally {
      setUploading(false);
    }
  }

  return (
    <aside className="pane">
      <div className="pane-scroll">
        <div className="pane-inner">
          {/* 1. Local PDF Upload Card */}
          <section className="panel-card">
            <div className="section-header">
              <p className="section-title">
                <Upload size={13} />
                {t.uploadSectionTitle}
              </p>
            </div>
            <form className="qa-form" onSubmit={handleUpload}>
              <input
                ref={fileRef}
                type="file"
                accept="application/pdf,.pdf"
                hidden
                onChange={(event) => pickFile(event.target.files?.[0])}
              />
              <div
                className={`dropzone ${dragOver ? "drag-over" : ""}`}
                role="button"
                tabIndex={0}
                onClick={() => fileRef.current?.click()}
                onKeyDown={(event) => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    fileRef.current?.click();
                  }
                }}
                onDragOver={(event) => {
                  event.preventDefault();
                  setDragOver(true);
                }}
                onDragLeave={() => setDragOver(false)}
                onDrop={handleDrop}
              >
                <div className="dropzone-icon">
                  <FileText size={16} />
                </div>
                <div className="dropzone-title">{t.uploadDropTitle}</div>
                <div className="dropzone-hint">{t.uploadDropHint}</div>
              </div>

              {selectedFile ? (
                <div className="selected-file-bar">
                  <span className="selected-file-name" title={selectedFile.name}>
                    <FileCheck2 size={13} style={{ verticalAlign: "-2px", marginRight: 5 }} />
                    {selectedFile.name} ({formatBytes(selectedFile.size)})
                  </span>
                  <button
                    type="button"
                    className="ghost-button"
                    onClick={clearSelectedFile}
                    title={t.uploadClearFile}
                  >
                    <X size={13} />
                  </button>
                </div>
              ) : null}

              <input
                className="field"
                value={uploadTitle}
                onChange={(event) => setUploadTitle(event.target.value)}
                placeholder={t.uploadOptionalTitle}
              />
              <button className="primary-button" disabled={uploading}>
                {uploading ? <Loader2 size={15} className="spin" /> : <Upload size={15} />}
                {uploading ? t.uploadButtonBusy : t.uploadButton}
              </button>
            </form>
          </section>

          {/* 2. Session Papers Switcher */}
          {recentPapers.length > 0 ? (
            <section className="panel-card">
              <div className="section-header">
                <p className="section-title">
                  <FolderClock size={13} />
                  {t.recentPapersTitle}
                </p>
                <span className="pill neutral">{recentPapers.length}</span>
              </div>
              <div className="recent-papers-list">
                {recentPapers.map((item) => {
                  const isCurrent = selectedPaper?.id === item.id;
                  return (
                    <button
                      type="button"
                      key={item.id}
                      className={`recent-paper-item ${isCurrent ? "active" : ""}`}
                      onClick={() => onPaperSelected(item)}
                    >
                      <div className="recent-paper-top">
                        <span className="recent-paper-title" title={item.title}>
                          {item.title}
                        </span>
                        {isCurrent ? <span className="pill">{t.currentBadge}</span> : null}
                      </div>
                      <div className="paper-meta">
                        {(item.pages || []).length} {t.pagesUnit} · {item.chunks_count || 0} {t.chunksUnit} ·{" "}
                        {formatParseStatus(item.parse_status, t)}
                      </div>
                    </button>
                  );
                })}
              </div>
            </section>
          ) : null}

          {/* 3. Multi-Source Academic Search */}
          <section className="panel-card">
            <div className="section-header">
              <p className="section-title">
                <BookOpen size={13} />
                {t.searchSectionTitle}
              </p>
            </div>
            <form onSubmit={submitSearch}>
              <div className="search-row">
                <input
                  className="field"
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                  placeholder={t.searchPlaceholder}
                />
                <button
                  className="icon-button primary-button"
                  title="Search papers"
                  aria-label="Search papers"
                  disabled={searching || query.trim().length < 2}
                >
                  {searching ? <Loader2 size={16} className="spin" /> : <Search size={16} />}
                </button>
              </div>

              <div className="quick-tags">
                <span className="small-muted">{t.searchQuickLabel}</span>
                {QUICK_QUERIES.map((preset) => (
                  <button
                    type="button"
                    key={preset}
                    className="quick-tag"
                    onClick={() => {
                      setQuery(preset);
                      void runSearch(preset);
                    }}
                  >
                    {preset.split(" ").slice(0, 2).join(" ")}
                  </button>
                ))}
              </div>

              <div className="filter-grid">
                <select
                  className="select"
                  value={source}
                  onChange={(event) => setSource(event.target.value)}
                >
                  <option value="all">{t.sourceAll}</option>
                  <option value="openalex">OpenAlex</option>
                  <option value="semantic_scholar">Semantic Scholar</option>
                  <option value="crossref">Crossref</option>
                  <option value="arxiv">arXiv</option>
                </select>
                <input
                  className="field"
                  inputMode="numeric"
                  value={yearFrom}
                  onChange={(event) => setYearFrom(event.target.value)}
                  placeholder={t.yearFromPlaceholder}
                />
                <input
                  className="field"
                  inputMode="numeric"
                  value={yearTo}
                  onChange={(event) => setYearTo(event.target.value)}
                  placeholder={t.yearToPlaceholder}
                />
              </div>

              <label className="check-row">
                <input
                  type="checkbox"
                  checked={hasPdf}
                  onChange={(event) => setHasPdf(event.target.checked)}
                />
                <span>{t.pdfOnlyLabel}</span>
              </label>
            </form>

            {sourceStatuses.length ? (
              <div className="source-status-list">
                {sourceStatuses.map((status) => (
                  <span
                    className={`source-status ${status.ok ? "ok" : "failed"}`}
                    key={status.source}
                    title={status.error || undefined}
                  >
                    {status.source}: {status.ok ? status.count : "failed"}
                  </span>
                ))}
              </div>
            ) : null}

            {results.length > 0 ? (
              <div className="result-list">
                {results.map((result, index) => {
                  const key = `${result.title}-${index}`;
                  const isImporting = importingKey === key;
                  return (
                    <article className="paper-card" key={key}>
                      <div className="paper-title">{result.title}</div>
                      <div className="paper-meta">
                        {[
                          result.year,
                          result.venue,
                          (result.authors || []).slice(0, 3).join(", "),
                        ]
                          .filter(Boolean)
                          .join(" · ")}
                      </div>
                      {result.abstract ? (
                        <div className="small-muted">{trim(result.abstract, 190)}</div>
                      ) : null}
                      <div className="source-pills">
                        {(result.sources || []).map((item) => (
                          <span className="pill neutral" key={item}>
                            {item}
                          </span>
                        ))}
                        {result.pdf_url ? <span className="pill">{t.pdfAvailableBadge}</span> : null}
                        {result.citation_count ? (
                          <span className="pill neutral">
                            {result.citation_count} {t.citesSuffix}
                          </span>
                        ) : null}
                      </div>
                      <button
                        type="button"
                        className="secondary-button"
                        onClick={() => handleImport(result, key)}
                        disabled={Boolean(importingKey)}
                      >
                        {isImporting ? (
                          <Loader2 size={15} className="spin" />
                        ) : (
                          <Download size={15} />
                        )}
                        {isImporting ? t.importingButton : t.importButton}
                      </button>
                    </article>
                  );
                })}
              </div>
            ) : (
              <p className="small-muted" style={{ margin: "10px 0 0" }}>
                {t.searchResultsEmpty}
              </p>
            )}
          </section>
        </div>
      </div>
    </aside>
  );
}

function trim(text: string, max: number) {
  return text.length <= max ? text : `${text.slice(0, max - 3)}...`;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}
