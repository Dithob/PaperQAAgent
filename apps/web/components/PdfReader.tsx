"use client";

import {
  ChevronLeft,
  ChevronRight,
  FileText,
  MoveHorizontal,
  Scaling,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import type { PDFDocumentProxy, PDFPageProxy, PageViewport } from "pdfjs-dist";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { CSSProperties } from "react";
import type { BoundingBox, PaperDetail } from "../lib/types";
import { pdfFileUrl } from "../lib/api";

const MIN_SCALE = 0.5;
const MAX_SCALE = 3;
// Keep in sync with the `.pdf-stage` padding in globals.css.
const STAGE_PADDING = 36;

type PdfModule = typeof import("pdfjs-dist");

type Props = {
  pageNumber: number;
  setPageNumber: (page: number) => void;
  paper: PaperDetail | null;
  activeCitation?: { pageNumber: number; bbox?: BoundingBox | null } | null;
};

export function PdfReader({ paper, activeCitation, pageNumber, setPageNumber }: Props) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const textLayerRef = useRef<HTMLDivElement | null>(null);
  const stageRef = useRef<HTMLDivElement | null>(null);
  const pdfjsRef = useRef<PdfModule | null>(null);
  const renderTaskRef = useRef<{ cancel: () => void } | null>(null);
  const [pdfDocument, setPdfDocument] = useState<PDFDocumentProxy | null>(null);
  const [pageCount, setPageCount] = useState(0);
  const [scale, setScale] = useState(1.15);
  const [viewport, setViewport] = useState<PageViewport | null>(null);
  const [baseSize, setBaseSize] = useState({ width: 0, height: 0 });
  const [loadError, setLoadError] = useState<string | null>(null);
  const localFile = paper?.localFile;
  const fileUrl = useMemo(() => pdfFileUrl(paper), [paper]);

  useEffect(() => {
    if (!fileUrl && !localFile) return;
    let cancelled = false;
    let loading: ReturnType<PdfModule["getDocument"]> | undefined;
    // pdfjs-dist is browser-only, so it stays a lazy import: a static import
    // would also load it during the server render, which makes the package
    // print "Please use the legacy build in Node.js environments" and pulls the
    // ~1 MB viewer into the initial bundle.
    import("pdfjs-dist")
      .then(async (pdfjs) => {
        pdfjsRef.current = pdfjs;
        // v6 only ships the ESM worker (`pdf.worker.min.mjs`); the legacy
        // `pdf.worker.min.js` was removed. Turbopack resolves this `new URL(...)`
        // at build time, so a wrong path fails the build instead of the page.
        pdfjs.GlobalWorkerOptions.workerSrc = new URL(
          "pdfjs-dist/build/pdf.worker.min.mjs",
          import.meta.url
        ).toString();
        if (cancelled) return;
        // The selected file is already available locally. Avoid a second download.
        const source = localFile ? { data: await localFile.arrayBuffer() } : { url: fileUrl! };
        if (cancelled) return;
        loading = pdfjs.getDocument(source);
        const doc = await loading.promise;
        if (!cancelled) {
          setPdfDocument(doc);
          setPageCount(doc.numPages);
          setLoadError(null);
        }
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        setPdfDocument(null);
        setPageCount(0);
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
      const canvas = canvasRef.current;
      const container = textLayerRef.current;
      const context = canvas?.getContext("2d");
      if (!canvas || !container || !context) return;

      const nextViewport = page.getViewport({ scale });
      const base = page.getViewport({ scale: 1 });
      const ratio = window.devicePixelRatio || 1;
      canvas.width = Math.floor(nextViewport.width * ratio);
      canvas.height = Math.floor(nextViewport.height * ratio);
      canvas.style.width = `${nextViewport.width}px`;
      canvas.style.height = `${nextViewport.height}px`;
      setViewport(nextViewport);
      setBaseSize({ width: base.width, height: base.height });

      renderTaskRef.current?.cancel();
      const task = page.render({
        canvas,
        canvasContext: context,
        viewport: nextViewport,
        transform: ratio === 1 ? undefined : [ratio, 0, 0, ratio, 0, 0],
      });
      renderTaskRef.current = task;
      try {
        await task.promise;
      } catch {
        // Superseded by a newer render (page/scale change) or cancelled.
        return;
      }
      if (cancelled) return;

      // Selectable text layer on top of the canvas.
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

  const fitWidth = useCallback(() => {
    const stage = stageRef.current;
    if (!stage || !baseSize.width) return;
    setScale(clampScale((stage.clientWidth - STAGE_PADDING) / baseSize.width));
  }, [baseSize.width]);

  const fitPage = useCallback(() => {
    const stage = stageRef.current;
    if (!stage || !baseSize.width || !baseSize.height) return;
    setScale(
      clampScale(
        Math.min(
          (stage.clientWidth - STAGE_PADDING) / baseSize.width,
          (stage.clientHeight - STAGE_PADDING) / baseSize.height
        )
      )
    );
  }, [baseSize.height, baseSize.width]);

  const highlight = useMemo(() => {
    if (!activeCitation?.bbox || activeCitation.pageNumber !== pageNumber || !viewport) {
      return null;
    }
    return toHighlight(activeCitation.bbox, viewport);
  }, [activeCitation, pageNumber, viewport]);

  if (!paper) {
    return (
      <main className="pane">
        <div className="empty-state">
          <div>
            <h1>PaperQAAgent</h1>
            <p>Search or upload a paper to start reading with cited answers.</p>
          </div>
        </div>
      </main>
    );
  }

  if (!fileUrl && !localFile) {
    return (
      <main className="pane">
        <div className="empty-state">
          <div>
            <h1>{paper.title}</h1>
            <p>This paper has metadata but no PDF asset yet.</p>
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

  return (
    <main className="pane">
      <div className="viewer-shell">
        <div className="viewer-toolbar">
          <div className="viewer-title">{paper.title}</div>
          <div className="status-row">
            <button className="icon-button secondary-button" title="Previous page" onClick={() => setPageNumber(Math.max(1, pageNumber - 1))}>
              <ChevronLeft size={17} />
            </button>
            <span className="status-badge"><FileText size={14} /> {pageNumber} / {pageCount || "-"}</span>
            <button className="icon-button secondary-button" title="Next page" onClick={() => setPageNumber(Math.min(pageCount || 1, pageNumber + 1))}>
              <ChevronRight size={17} />
            </button>
            <button className="icon-button secondary-button" title="Zoom out" onClick={() => setScale(clampScale(scale - 0.1))}>
              <ZoomOut size={17} />
            </button>
            <button className="icon-button secondary-button" title="Zoom in" onClick={() => setScale(clampScale(scale + 0.1))}>
              <ZoomIn size={17} />
            </button>
            <button className="icon-button secondary-button" title="Fit width" onClick={fitWidth}>
              <MoveHorizontal size={17} />
            </button>
            <button className="icon-button secondary-button" title="Fit page" onClick={fitPage}>
              <Scaling size={17} />
            </button>
          </div>
        </div>
        <div className="pdf-stage" ref={stageRef}>
          {loadError ? (
            <div className="empty-state">
              <div>
                <h1>Could not open this PDF</h1>
                <p>{loadError}</p>
              </div>
            </div>
          ) : (
            <div className="pdf-page-wrap" style={pageStyle}>
              <canvas ref={canvasRef} />
              <div className="textLayer" ref={textLayerRef} />
              {highlight ? <div className="highlight" style={highlight} /> : null}
            </div>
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

/**
 * Map a PyMuPDF bounding box onto the current viewport.
 *
 * PyMuPDF reports coordinates from the top-left corner, while PDF user space
 * (which `convertToViewportPoint` expects) starts at the bottom-left, so the
 * vertical axis is flipped around the page height. Going through the viewport
 * instead of multiplying by the scale keeps the highlight correct on rotated
 * pages and across non-zero view offsets.
 */
function toHighlight(bbox: BoundingBox, viewport: PageViewport) {
  const [x0, y0] = viewport.convertToViewportPoint(bbox.x0, bbox.page_height - bbox.y1);
  const [x1, y1] = viewport.convertToViewportPoint(bbox.x1, bbox.page_height - bbox.y0);
  return {
    left: Math.min(x0, x1),
    top: Math.min(y0, y1),
    width: Math.max(8, Math.abs(x1 - x0)),
    height: Math.max(8, Math.abs(y1 - y0)),
  };
}
