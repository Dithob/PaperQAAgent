"use client";

import {
  AlertTriangle,
  ChevronLeft,
  ChevronRight,
  FileSearch,
  FileText,
  Loader2,
  MoveHorizontal,
  Scaling,
  Target,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import type { PDFDocumentProxy, PDFPageProxy, PageViewport } from "pdfjs-dist";
import { FormEvent, useEffect, useMemo, useRef, useState } from "react";
import type { CSSProperties } from "react";
import { pdfFileUrl } from "../lib/api";
import { useI18n } from "../lib/i18n";
import type { BoundingBox, PaperDetail } from "../lib/types";
import { FormatPepperBadge } from "./PurperLogo";

const MIN_SCALE = 0.1;
const MAX_SCALE = 3;

type PdfModule = typeof import("pdfjs-dist");

type Props = {
  pageNumber: number;
  setPageNumber: (page: number) => void;
  paper: PaperDetail | null;
  citedPages?: number[];
  activeCitation?: {
    chunkId?: string;
    pageNumber: number;
    bbox?: BoundingBox | null;
  } | null;
};

export function PdfReader({
  paper,
  citedPages = [],
  activeCitation,
  pageNumber: requestedPage,
  setPageNumber,
}: Props) {
  const { locale, t } = useI18n();
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const textLayerRef = useRef<HTMLDivElement | null>(null);
  const stageRef = useRef<HTMLDivElement | null>(null);
  const highlightRef = useRef<HTMLDivElement | null>(null);
  const pdfjsRef = useRef<PdfModule | null>(null);
  const renderTaskRef = useRef<{ cancel: () => void } | null>(null);

  const [pdfDocument, setPdfDocument] = useState<PDFDocumentProxy | null>(null);
  const [pageCount, setPageCount] = useState(0);
  const pageNumber = Math.max(1, Math.min(requestedPage, pageCount || 1));
  const [fitMode, setFitMode] = useState<"width" | "page" | "manual">("width");
  const [scale, setScale] = useState(1.05);
  const [viewport, setViewport] = useState<PageViewport | null>(null);
  const [baseSize, setBaseSize] = useState({ width: 0, height: 0 });
  const [loadingDoc, setLoadingDoc] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [editingPage, setEditingPage] = useState(false);
  const [jumpInput, setJumpInput] = useState("");

  const localFile = paper?.localFile;
  const fileUrl = useMemo(() => pdfFileUrl(paper), [paper]);

  useEffect(() => {
    if (!fileUrl && !localFile) return;
    let cancelled = false;
    let loading: ReturnType<PdfModule["getDocument"]> | undefined;
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setLoadingDoc(true);

    import("pdfjs-dist")
      .then(async (pdfjs) => {
        pdfjsRef.current = pdfjs;
        pdfjs.GlobalWorkerOptions.workerSrc = new URL(
          "pdfjs-dist/build/pdf.worker.min.mjs",
          import.meta.url
        ).toString();
        if (cancelled) return;
        const source = localFile ? { data: await localFile.arrayBuffer() } : { url: fileUrl! };
        if (cancelled) return;
        loading = pdfjs.getDocument(source);
        const doc = await loading.promise;
        if (!cancelled) {
          setPdfDocument(doc);
          setPageCount(doc.numPages);
          setLoadError(null);
          setLoadingDoc(false);
        }
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        setPdfDocument(null);
        setPageCount(0);
        setLoadingDoc(false);
        setLoadError(error instanceof Error ? error.message : "Could not load the PDF.");
      });
    return () => {
      cancelled = true;
      void loading?.destroy();
    };
  }, [fileUrl, localFile]);

  useEffect(() => {
    if (!pdfDocument) return;
    let cancelled = false;

    const draw = async () => {
      const page: PDFPageProxy = await pdfDocument.getPage(pageNumber);
      if (cancelled) return;
      const base = page.getViewport({ scale: 1 });
      setBaseSize({ width: base.width, height: base.height });

      const canvas = canvasRef.current;
      const container = textLayerRef.current;
      const context = canvas?.getContext("2d");
      if (!canvas || !container || !context) return;

      const nextViewport = page.getViewport({ scale });
      const ratio = window.devicePixelRatio || 1;
      const pixelWidth = Math.floor(nextViewport.width * ratio);
      const pixelHeight = Math.floor(nextViewport.height * ratio);

      const offscreen = document.createElement("canvas");
      offscreen.width = pixelWidth;
      offscreen.height = pixelHeight;
      const offscreenContext = offscreen.getContext("2d");
      if (!offscreenContext) return;

      renderTaskRef.current?.cancel();
      const task = page.render({
        canvas: offscreen,
        canvasContext: offscreenContext,
        viewport: nextViewport,
        transform: ratio === 1 ? undefined : [ratio, 0, 0, ratio, 0, 0],
      });
      renderTaskRef.current = task;
      try {
        await task.promise;
      } catch {
        return;
      }
      if (cancelled) return;

      canvas.width = pixelWidth;
      canvas.height = pixelHeight;
      canvas.style.width = `${nextViewport.width}px`;
      canvas.style.height = `${nextViewport.height}px`;
      context.drawImage(offscreen, 0, 0);
      setViewport(nextViewport);

      container.replaceChildren();
      const textContent = await page.getTextContent();
      if (cancelled) return;
      const pdfjs = pdfjsRef.current;
      if (!pdfjs) return;
      const layer = new pdfjs.TextLayer({
        textContentSource: textContent,
        container,
        viewport: nextViewport,
      });
      await layer.render();
    };

    draw().catch((error: unknown) => {
      if (cancelled) return;
      setLoadError(error instanceof Error ? error.message : "Could not render the page.");
    });
    return () => {
      cancelled = true;
      renderTaskRef.current?.cancel();
    };
  }, [pdfDocument, pageNumber, scale]);

  useEffect(() => {
    const stage = stageRef.current;
    if (!stage || !baseSize.width || !baseSize.height || fitMode === "manual") return;
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect;
      if (!width || !height) return;
      const fitWidth = width / baseSize.width;
      const fitted = fitMode === "page" ? Math.min(fitWidth, height / baseSize.height) : fitWidth;
      setScale(clampScale(Math.floor(fitted * 100) / 100));
    });
    observer.observe(stage);
    return () => observer.disconnect();
  }, [baseSize.height, baseSize.width, fitMode]);

  function zoomBy(delta: number) {
    setFitMode("manual");
    setScale((current) => clampScale(current + delta));
  }

  const highlight = useMemo(() => {
    if (!activeCitation?.bbox || activeCitation.pageNumber !== pageNumber || !viewport) {
      return null;
    }
    return toHighlight(activeCitation.bbox, viewport);
  }, [activeCitation, pageNumber, viewport]);

  useEffect(() => {
    if (!highlight || !stageRef.current) return;
    const stage = stageRef.current;
    const desiredTop = Math.max(
      0,
      highlight.top - Math.max(36, (stage.clientHeight - highlight.height) / 2)
    );
    stage.scrollTo({ top: desiredTop, behavior: "smooth" });
  }, [highlight]);

  function openPageJump() {
    if (!pageCount) return;
    setJumpInput(String(pageNumber));
    setEditingPage(true);
  }

  function submitPageJump(event: FormEvent) {
    event.preventDefault();
    const parsed = Number.parseInt(jumpInput, 10);
    if (Number.isFinite(parsed) && pageCount > 0) {
      setPageNumber(Math.min(pageCount, Math.max(1, parsed)));
    }
    setEditingPage(false);
  }

  if (!paper) {
    return (
      <main className="pane reader-pane">
        <div className="empty-state">
          <div className="empty-state-card">
            <div className="empty-state-icon">
              <FileSearch size={22} />
            </div>
            <h2>{t.readerEmptyHeading}</h2>
            <p>{t.readerEmptyDesc}</p>
          </div>
        </div>
      </main>
    );
  }

  if (!fileUrl && !localFile) {
    return (
      <main className="pane reader-pane">
        <div className="empty-state">
          <div className="empty-state-card">
            <div className="empty-state-icon">
              <FileText size={22} />
            </div>
            <h2>{t.readerNoPdfHeading}</h2>
            <p>{t.readerNoPdfDesc}</p>
          </div>
        </div>
      </main>
    );
  }

  const pageStyle = {
    width: viewport?.width || undefined,
    height: viewport?.height || undefined,
    "--total-scale-factor": scale,
  } as CSSProperties;

  const validCitedPages = citedPages
    .filter((p) => p >= 1 && (!pageCount || p <= pageCount))
    .sort((a, b) => a - b)
    .slice(0, 5);
  const showHeatStrip = validCitedPages.length > 1;

  return (
    <main className="pane reader-pane">
      <div className="viewer-shell">
        <div className="viewer-toolbar">
          <div className="viewer-title-group">
            <FormatPepperBadge format="pdf" />
            <div className="viewer-title" title={paper.title}>
              {locale === "zh" ? "BBox 原位画布" : "BBox Canvas"}
            </div>
            {highlight ? (
              <span className="inline-citation-btn" style={{ cursor: "default" }}>
                <Target size={10} />
                {t.activeHighlightBadge(pageNumber)}
              </span>
            ) : null}
          </div>

          <div className="viewer-controls">
            {showHeatStrip ? (
              <div className="cited-heat-strip">
                {validCitedPages.map((p) => (
                  <button
                    key={p}
                    type="button"
                    className={`cited-heat-btn ${p === pageNumber ? "active" : ""}`}
                    onClick={() => setPageNumber(p)}
                  >
                    p.{p}
                  </button>
                ))}
              </div>
            ) : null}

            <div className="toolbar-group">
              <button
                type="button"
                className="icon-button"
                title="Previous page"
                aria-label="Previous page"
                disabled={pageNumber <= 1}
                onClick={() => setPageNumber(Math.max(1, pageNumber - 1))}
              >
                <ChevronLeft size={16} />
              </button>

              {editingPage ? (
                <form className="page-jump-form" onSubmit={submitPageJump}>
                  <input
                    className="page-jump-input"
                    autoFocus
                    inputMode="numeric"
                    value={jumpInput}
                    onChange={(event) => setJumpInput(event.target.value)}
                    onBlur={() => setEditingPage(false)}
                    onKeyDown={(event) => {
                      if (event.key === "Escape") setEditingPage(false);
                    }}
                  />
                  <span className="small-muted">/ {pageCount || "-"}</span>
                </form>
              ) : (
                <button
                  type="button"
                  className="page-jump-btn"
                  title={t.pageJumpPrompt}
                  onClick={openPageJump}
                >
                  <FileText size={13} />
                  <span>
                    {pageNumber} / {pageCount || "-"}
                  </span>
                </button>
              )}

              <button
                type="button"
                className="icon-button"
                title="Next page"
                aria-label="Next page"
                disabled={pageCount > 0 && pageNumber >= pageCount}
                onClick={() => setPageNumber(Math.min(pageCount || 1, pageNumber + 1))}
              >
                <ChevronRight size={16} />
              </button>
            </div>

            <div className="toolbar-group">
              <button
                type="button"
                className="icon-button"
                title="Zoom out"
                aria-label="Zoom out"
                onClick={() => zoomBy(-0.1)}
              >
                <ZoomOut size={15} />
              </button>
              <span className="zoom-readout">{Math.round(scale * 100)}%</span>
              <button
                type="button"
                className="icon-button"
                title="Zoom in"
                aria-label="Zoom in"
                onClick={() => zoomBy(0.1)}
              >
                <ZoomIn size={15} />
              </button>
              <button
                type="button"
                className="icon-button"
                title="Fit width"
                aria-label="Fit width"
                onClick={() => setFitMode("width")}
              >
                <MoveHorizontal size={15} />
              </button>
              <button
                type="button"
                className="icon-button"
                title="Fit page"
                aria-label="Fit page"
                onClick={() => setFitMode("page")}
              >
                <Scaling size={15} />
              </button>
            </div>
          </div>
        </div>

        <div className="pdf-stage" ref={stageRef}>
          {loadError ? (
            <div className="empty-state" style={{ background: "transparent" }}>
              <div className="empty-state-card">
                <div className="empty-state-icon" style={{ color: "var(--danger)" }}>
                  <AlertTriangle size={22} />
                </div>
                <h2>{t.readerErrorHeading}</h2>
                <p>{loadError}</p>
              </div>
            </div>
          ) : (
            <>
              {loadingDoc ? (
                <div
                  className="status-badge"
                  style={{ marginBottom: 12, display: "inline-flex" }}
                >
                  <Loader2 size={13} className="spin" />
                  {t.readerLoading}
                </div>
              ) : null}
              <div className="pdf-page-wrap" style={pageStyle}>
                <canvas ref={canvasRef} />
                <div className="textLayer" ref={textLayerRef} />
                {highlight ? (
                  <div
                    ref={highlightRef}
                    key={`${activeCitation?.chunkId || "hl"}-${pageNumber}`}
                    className="highlight"
                    style={highlight}
                  />
                ) : null}
              </div>
            </>
          )}
        </div>
      </div>
    </main>
  );
}

function clampScale(value: number) {
  if (!Number.isFinite(value)) return 1;
  return Math.min(MAX_SCALE, Math.max(MIN_SCALE, Math.round(value * 100) / 100));
}

function toHighlight(bbox: BoundingBox, viewport: PageViewport) {
  const [x0, y0] = viewport.convertToViewportPoint(bbox.x0, bbox.page_height - bbox.y1);
  const [x1, y1] = viewport.convertToViewportPoint(bbox.x1, bbox.page_height - bbox.y0);
  const padX = 7;
  const padY = 5;
  const rawLeft = Math.min(x0, x1) - padX;
  const rawTop = Math.min(y0, y1) - padY;
  const left = Math.max(2, rawLeft);
  const top = Math.max(2, rawTop);
  const width = Math.min(
    Math.max(12, Math.abs(x1 - x0) + padX * 2),
    Math.max(12, viewport.width - left - 2)
  );
  const height = Math.min(
    Math.max(12, Math.abs(y1 - y0) + padY * 2),
    Math.max(12, viewport.height - top - 2)
  );
  return { left, top, width, height };
}
