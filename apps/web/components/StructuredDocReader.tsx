"use client";

import { Target, ZoomIn, ZoomOut } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useI18n } from "../lib/i18n";
import type { Citation, DocumentFormat, PaperDetail } from "../lib/types";
import { FormatPepperBadge } from "./PurperLogo";

type DocxBlockPayload = {
  index: number;
  type: "heading" | "paragraph" | "table" | "list";
  text: string;
  section?: string;
  level?: number;
  rows?: string[][];
};

type ParsedLineRow = {
  lineNo: number;
  text: string;
  section?: string;
};

type Props = {
  paper: PaperDetail;
  activeCitation: Citation | null;
  locateSeq?: number;
};

export function StructuredDocReader({ paper, activeCitation, locateSeq = 0 }: Props) {
  const { locale, t } = useI18n();
  const stageRef = useRef<HTMLDivElement | null>(null);
  const [fontScale, setFontScale] = useState(1);
  const [selectedSection, setSelectedSection] = useState("");
  const docFormat: DocumentFormat = paper.doc_format || "txt";

  const parsed = useMemo(() => parseStructuredPages(paper), [paper]);

  const highlightRange = useMemo(() => {
    const loc = activeCitation?.locator;
    if (!loc) return null;
    if (loc.kind === "docx_block" && loc.block_start) {
      return {
        kind: "docx_block" as const,
        start: loc.block_start,
        end: loc.block_end || loc.block_start,
        label: loc.label,
      };
    }
    if (loc.kind === "text_lines" && loc.line_start) {
      return {
        kind: "text_lines" as const,
        start: loc.line_start,
        end: loc.line_end || loc.line_start,
        label: loc.label,
      };
    }
    return null;
  }, [activeCitation]);

  useEffect(() => {
    if (!highlightRange || !stageRef.current) return;
    const targetId =
      highlightRange.kind === "docx_block"
        ? `doc-block-${highlightRange.start}`
        : `doc-line-${highlightRange.start}`;
    const el = stageRef.current.querySelector<HTMLElement>(`#${targetId}`);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }, [highlightRange, locateSeq]);

  function jumpToSection(anchorId: string) {
    setSelectedSection(anchorId);
    if (!anchorId || !stageRef.current) return;
    const el = stageRef.current.querySelector<HTMLElement>(`#${anchorId}`);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }

  function adjustFont(delta: number) {
    setFontScale((prev) => Math.min(1.4, Math.max(0.8, Math.round((prev + delta) * 100) / 100)));
  }

  return (
    <main className="pane">
      <div className="viewer-shell">
        <div className="viewer-toolbar">
          <div className="viewer-title-group">
            <FormatPepperBadge format={docFormat} />
            <div className="viewer-title" title={paper.title}>
              {docFormat === "docx"
                ? locale === "zh"
                  ? "OOXML 结构视图 · 段落与二维表"
                  : "OOXML Blocks & Tables"
                : locale === "zh"
                  ? "源码检视图 · 行区间溯源"
                  : "Source Line Provenance"}
            </div>
            {highlightRange ? (
              <span className="inline-citation-btn" style={{ cursor: "default" }}>
                <Target size={10} />
                {t.activeAnchorBadge(highlightRange.label)}
              </span>
            ) : null}
          </div>

          <div className="viewer-controls">
            {parsed.outline.length > 0 ? (
              <select
                className="select compact-select"
                style={{ maxWidth: 180, height: 32, padding: "0 8px", fontSize: 12 }}
                value={selectedSection}
                onChange={(event) => jumpToSection(event.target.value)}
              >
                <option value="">{t.structOutlineAll}</option>
                {parsed.outline.map((sec) => (
                  <option key={sec.anchorId} value={sec.anchorId}>
                    {sec.title}
                  </option>
                ))}
              </select>
            ) : null}

            <div className="toolbar-group">
              <button
                type="button"
                className="icon-button"
                title={t.structFontSmaller}
                aria-label={t.structFontSmaller}
                onClick={() => adjustFont(-0.1)}
              >
                <ZoomOut size={15} />
              </button>
              <span className="zoom-readout">{Math.round(fontScale * 100)}%</span>
              <button
                type="button"
                className="icon-button"
                title={t.structFontLarger}
                aria-label={t.structFontLarger}
                onClick={() => adjustFont(0.1)}
              >
                <ZoomIn size={15} />
              </button>
            </div>
          </div>
        </div>

        <div className="struct-stage" ref={stageRef} style={{ fontSize: `${14 * fontScale}px` }}>
          {parsed.mode === "docx" ? (
            <div className="struct-document-sheet">
              {parsed.blocks.map((block) => {
                const isHighlighted =
                  highlightRange?.kind === "docx_block" &&
                  block.index >= highlightRange.start &&
                  block.index <= highlightRange.end;
                return (
                  <div
                    key={block.index}
                    id={`doc-block-${block.index}`}
                    className={`struct-block ${isHighlighted ? "highlighted" : ""}`}
                  >
                    <span className="struct-block-anchor">¶{block.index}</span>
                    {block.type === "heading" ? (
                      <div
                        className={
                          (block.level || 2) === 1
                            ? "struct-heading-1"
                            : (block.level || 2) === 2
                              ? "struct-heading-2"
                              : "struct-heading-3"
                        }
                      >
                        {block.text}
                      </div>
                    ) : block.type === "table" && block.rows?.length ? (
                      <div className="struct-table-wrap">
                        <table className="struct-table">
                          <tbody>
                            {block.rows.map((row, rIdx) => (
                              <tr key={rIdx}>
                                {row.map((cell, cIdx) => (
                                  <td key={cIdx}>{cell}</td>
                                ))}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    ) : block.type === "list" ? (
                      <div className="struct-list-item">{block.text}</div>
                    ) : (
                      <div className="struct-paragraph">{block.text}</div>
                    )}
                  </div>
                );
              })}
            </div>
          ) : (
            <div className="struct-lines-sheet">
              {parsed.lines.map((row) => {
                const isHighlighted =
                  highlightRange?.kind === "text_lines" &&
                  row.lineNo >= highlightRange.start &&
                  row.lineNo <= highlightRange.end;
                const lineClass = classifyLineStyle(row.text, docFormat);
                return (
                  <div
                    key={row.lineNo}
                    id={`doc-line-${row.lineNo}`}
                    className={`struct-line-row ${isHighlighted ? "highlighted" : ""}`}
                  >
                    <span className="struct-line-gutter">{row.lineNo}</span>
                    <div className={`struct-line-content ${lineClass}`}>
                      {row.text || "\u00A0"}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </main>
  );
}

function classifyLineStyle(line: string, format: DocumentFormat): string {
  if (format !== "markdown") return "";
  const trimmed = line.trim();
  if (/^#\s+/.test(trimmed)) return "md-h1";
  if (/^#{2,3}\s+/.test(trimmed)) return "md-h2";
  if (/^```/.test(trimmed) || /^    \S/.test(line)) return "md-code";
  return "";
}

function parseStructuredPages(paper: PaperDetail): {
  mode: "docx" | "lines";
  blocks: DocxBlockPayload[];
  lines: ParsedLineRow[];
  outline: { anchorId: string; title: string }[];
} {
  const blocks: DocxBlockPayload[] = [];
  const lines: ParsedLineRow[] = [];
  const outline: { anchorId: string; title: string }[] = [];
  let isDocx = paper.doc_format === "docx";

  for (const page of paper.pages || []) {
    try {
      const data = JSON.parse(page.text) as {
        format?: string;
        blocks?: DocxBlockPayload[];
        line_offset?: number;
        lines?: string[];
      };
      if (data.format === "docx" && Array.isArray(data.blocks)) {
        isDocx = true;
        for (const blk of data.blocks) {
          blocks.push(blk);
          if (blk.type === "heading") {
            outline.push({
              anchorId: `doc-block-${blk.index}`,
              title: blk.text.slice(0, 48),
            });
          }
        }
        continue;
      }
      if (Array.isArray(data.lines)) {
        const offset = typeof data.line_offset === "number" ? data.line_offset : lines.length + 1;
        data.lines.forEach((lineText, idx) => {
          const lineNo = offset + idx;
          lines.push({ lineNo, text: lineText });
          const mdHeading = lineText.trim().match(/^(#{1,3})\s+(.+)$/);
          if (mdHeading) {
            outline.push({
              anchorId: `doc-line-${lineNo}`,
              title: mdHeading[2].trim().slice(0, 48),
            });
          }
        });
        continue;
      }
    } catch {
      // Fallback if plain text was stored directly in page.text
    }
    const rawLines = (page.text || "").split(/\r?\n/);
    const startNo = lines.length + 1;
    rawLines.forEach((lineText, idx) => {
      lines.push({ lineNo: startNo + idx, text: lineText });
    });
  }

  return {
    mode: isDocx && blocks.length > 0 ? "docx" : "lines",
    blocks,
    lines,
    outline,
  };
}
