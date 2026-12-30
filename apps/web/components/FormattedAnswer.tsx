import { Target } from "lucide-react";
import type { ReactNode } from "react";
import type { Citation } from "../lib/types";

export function FormattedAnswer({
  text,
  citations,
  onCitationSelected,
}: {
  text: string;
  citations: Citation[];
  onCitationSelected: (citation: Citation) => void;
}) {
  const lines = text.split(/\r?\n/);
  if (lines[0] === "| 文档 | 分析与原文依据 |" && lines[1] === "| --- | --- |") {
    const rows = lines.slice(2).filter(line => line.startsWith("| D"));
    return (
      <>
        <table className="answer-table comparison-table">
          <thead><tr><th>文档</th><th>分析与原文依据</th></tr></thead>
          <tbody>{rows.map((line, i) => {
            const [title, value] = line.slice(2, -2).split(" | ");
            return <tr key={i}><td>{title}</td><td>{renderInline(value || "", citations, onCitationSelected)}</td></tr>;
          })}</tbody>
        </table>
        {lines.slice(2 + rows.length).filter(Boolean).map((line, i) =>
          <p className="answer-paragraph" key={i}>{renderInline(line, citations, onCitationSelected)}</p>)}
      </>
    );
  }
  if (/^\| # \| (上轮回答|Previous answer) \|$/.test(lines[0]) && lines[1] === "| --- | --- |") {
    return (
      <table className="answer-table">
        <thead><tr><th>#</th><th>{lines[0].split(" | ")[1].slice(0, -2)}</th></tr></thead>
        <tbody>{lines.slice(2).map((line, idx) => {
          const cell = line.replace(/^\| \d+ \| /, "").replace(/ \|$/, "").replace(/\\([\\|])/g, "$1");
          return <tr key={idx}><td>{idx + 1}</td><td>{renderInline(cell, citations, onCitationSelected)}</td></tr>;
        })}</tbody>
      </table>
    );
  }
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

const INLINE_TOKEN_REGEX =
  /(\[D\d+-\d+\]|\*\*.+?\*\*|`[^`]+`|\[(?:p\.?\s*\d+|Page\s+\d+|(?:§[^\]¶]*?·\s*)?¶\d+(?:\s*[-–]\s*¶?\d+)?|L\d+(?:\s*[-–]\s*L?\d+)?)\])/gi;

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
    const evidenceId = part.match(/^\[(D\d+-\d+)\]$/)?.[1];
    if (evidenceId) {
      const source = citations.find(c => c.evidence_id === evidenceId);
      if (source) return (
        <button type="button" key={idx} className="inline-citation-btn" data-source={source.document_id}
          title={source.document_title || evidenceId} onClick={() => onCitationSelected(source)}>
          <Target size={10}/> D{source.document_index} · {source.locator?.label || "p." + source.page_number}
        </button>
      );
    }
    const pageMatch = part.match(/^\[(?:p\.?\s*|Page\s+)(\d+)\]$/i);
    if (pageMatch) {
      const pageNum = Number(pageMatch[1]);
      const citation = citations.find(
        (item) =>
          (!item.locator || item.locator.kind === "pdf_bbox") && item.page_number === pageNum
      );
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
    const blockMatch = part.match(/^\[(?:§[^\]¶]*?·\s*)?¶(\d+)(?:\s*[-–]\s*¶?(\d+))?\]$/);
    if (blockMatch) {
      const bStart = Number(blockMatch[1]);
      const bEnd = blockMatch[2] ? Number(blockMatch[2]) : bStart;
      const label = bStart === bEnd ? `¶${bStart}` : `¶${bStart}-${bEnd}`;
      const citation = citations.find((item) => {
        const loc = item.locator;
        if (!loc || loc.kind !== "docx_block" || !loc.block_start) return false;
        const cEnd = loc.block_end || loc.block_start;
        return loc.block_start <= bStart && bStart <= bEnd && bEnd <= cEnd;
      });
      if (citation) {
        return (
          <button
            type="button"
            key={idx}
            className="inline-citation-btn"
            onClick={() => onCitationSelected({
              ...citation,
              locator: { ...citation.locator!, label, block_start: bStart, block_end: bEnd },
            })}
            title={`Jump to paragraph ${label}`}
          >
            <Target size={10} />
            {label}
          </button>
        );
      }
    }
    const lineMatch = part.match(/^\[L(\d+)(?:\s*[-–]\s*L?(\d+))?\]$/i);
    if (lineMatch) {
      const lStart = Number(lineMatch[1]);
      const lEnd = lineMatch[2] ? Number(lineMatch[2]) : lStart;
      const label = lStart === lEnd ? `L${lStart}` : `L${lStart}-${lEnd}`;
      const citation = citations.find((item) => {
        const loc = item.locator;
        if (!loc || loc.kind !== "text_lines" || !loc.line_start) return false;
        const cEnd = loc.line_end || loc.line_start;
        return loc.line_start <= lStart && lStart <= lEnd && lEnd <= cEnd;
      });
      if (citation) {
        return (
          <button
            type="button"
            key={idx}
            className="inline-citation-btn"
            onClick={() => onCitationSelected({
              ...citation,
              locator: { ...citation.locator!, label, line_start: lStart, line_end: lEnd },
            })}
            title={`Jump to lines ${label}`}
          >
            <Target size={10} />
            {label}
          </button>
        );
      }
    }
    return <span key={idx}>{part}</span>;
  });
}
