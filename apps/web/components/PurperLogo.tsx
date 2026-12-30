"use client";

import { useId } from "react";
import type { DocumentFormat, ReasoningLevel } from "../lib/types";

export function PurperMark({
  size = 30,
  tile = true,
  className = "",
}: {
  size?: number;
  tile?: boolean;
  className?: string;
}) {
  const uid = useId().replace(/:/g, "");
  const gradId = `purperGrad_${uid}`;
  const dropId = `purperDrop_${uid}`;

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      aria-hidden="true"
    >
      <defs>
        <linearGradient id={gradId} x1="-7" y1="-7" x2="10" y2="12" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#8B5CF6" />
          <stop offset="55%" stopColor="#5E2D91" />
          <stop offset="100%" stopColor="#381560" />
        </linearGradient>
        <filter id={dropId} x="-16" y="-16" width="36" height="36">
          <feDropShadow dx="0" dy="1.8" stdDeviation="1.6" floodColor="#1E0B36" floodOpacity="0.26" />
        </filter>
      </defs>

      {tile ? (
        <rect
          x="3"
          y="3"
          width="58"
          height="58"
          rx="14"
          fill="var(--logo-tile-bg, #F6F3FA)"
          stroke="var(--logo-tile-border, #DFD5F0)"
          strokeWidth="1.6"
        />
      ) : null}

      {/* Card 1 (Bottom of hand, -20 deg): Word Indigo-Blue */}
      <g transform="rotate(-20 26 50)">
        <rect x="22" y="15" width="24" height="33" rx="3.5" fill="#EEF2FF" stroke="#4353B8" strokeWidth="1.6" />
        <rect x="25" y="18.5" width="4.5" height="2.4" rx="1" fill="#4353B8" />
      </g>

      {/* Card 2 (Middle of hand, -9 deg): PDF Chili-Crimson */}
      <g transform="rotate(-9 26 50)">
        <rect x="22" y="15" width="24" height="33" rx="3.5" fill="#FFF1F3" stroke="#D9485F" strokeWidth="1.6" />
        <rect x="25" y="18.5" width="4.5" height="2.4" rx="1" fill="#D9485F" />
      </g>

      {/* Card 3 (Top of hand, +2 deg): Main Document White with Violet BBox */}
      <g transform="rotate(2 26 50)">
        <rect x="22" y="15" width="24" height="33" rx="3.5" fill="#FFFFFF" stroke="#C7B9E3" strokeWidth="1.6" />
        <line x1="26" y1="21" x2="39" y2="21" stroke="#CBD5E1" strokeWidth="1.9" strokeLinecap="round" />
        <rect
          x="25.5"
          y="25"
          width="16.5"
          height="7"
          rx="1.8"
          fill="#7C3AED"
          fillOpacity="0.14"
          stroke="#7C3AED"
          strokeWidth="1.25"
        />
        <line x1="26" y1="36" x2="35" y2="36" stroke="#CBD5E1" strokeWidth="1.9" strokeLinecap="round" />
      </g>

      {/* Compact Purple Pepper Seal at bottom-right */}
      <g transform="translate(42.5, 41.5) rotate(-6)" filter={`url(#${dropId})`}>
        <path
          d="M-6.5 -4.5C-9 3.5 -4.5 11 9.5 11.8C3 8 2.6 1.2 5.8 -5C2.5 -7.5 -3.8 -7.5 -6.5 -4.5Z"
          fill={`url(#${gradId})`}
        />
        <path
          d="M-4.2 -2.2C-5.3 2.5 -3.5 7.2 1.5 9.6"
          stroke="#EDE9FE"
          strokeOpacity="0.58"
          strokeWidth="1.6"
          strokeLinecap="round"
        />
        <path
          d="M-6.2 -4.5C-3.5 -7 2.5 -7 5.6 -5C3 -3.5 1.1 -4.4 -0.5 -5.6C-2.1 -4.4 -4 -3.5 -6.2 -4.5Z"
          fill="#1F8268"
        />
        <path
          d="M-0.4 -6.4C-0.2 -9.4 2 -11.2 5 -10.8"
          stroke="#1F8268"
          strokeWidth="2.4"
          strokeLinecap="round"
        />
      </g>
    </svg>
  );
}

/**
 * Standalone Purple Pepper + Botanical Calyx micro-emblem for spice depth & agent seals.
 */
export function PepperIcon({
  size = 14,
  tone = "purper",
  className = "",
}: {
  size?: number;
  tone?: "purper" | "chili" | "muted";
  className?: string;
}) {
  const uid = useId().replace(/:/g, "");
  const gradId = `pepSolo_${uid}`;
  const fill =
    tone === "chili"
      ? "#D9485F"
      : tone === "muted"
        ? "currentColor"
        : `url(#${gradId})`;

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 20 20"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      aria-hidden="true"
    >
      {tone === "purper" ? (
        <defs>
          <linearGradient id={gradId} x1="4" y1="4" x2="15" y2="18" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#9366F9" />
            <stop offset="55%" stopColor="#5E2D91" />
            <stop offset="100%" stopColor="#3B1564" />
          </linearGradient>
        </defs>
      ) : null}
      <path
        d="M5.2 6.8C3.5 11.8 6.2 16.8 15.6 17.4C11.2 14.8 10.8 10.4 13.2 6.4C11.1 4.8 6.9 4.8 5.2 6.8Z"
        fill={fill}
        opacity={tone === "muted" ? 0.32 : 1}
      />
      <path
        d="M6.8 8.2C6.1 11.2 7.2 14.1 10.4 15.7"
        stroke="#F3EEFF"
        strokeOpacity={tone === "muted" ? 0 : 0.55}
        strokeWidth="1.2"
        strokeLinecap="round"
      />
      <path
        d="M5.4 6.7C7.2 5.1 11.1 5.1 13.1 6.4C11.4 7.4 10.1 6.8 9.1 6C8.1 6.8 6.8 7.4 5.4 6.7Z"
        fill={tone === "muted" ? "currentColor" : "#1F8268"}
        opacity={tone === "muted" ? 0.35 : 1}
      />
      <path
        d="M9.1 5.5C9.2 3.4 10.8 2.2 12.9 2.5"
        stroke={tone === "muted" ? "currentColor" : "#1F8268"}
        strokeOpacity={tone === "muted" ? 0.35 : 1}
        strokeWidth="1.7"
        strokeLinecap="round"
      />
    </svg>
  );
}

/**
 * 1-to-3 Purple Pepper heat indicator matching Mild / Crisp / Sharp retrieval depth.
 */
export function SpiceMeter({ level }: { level: ReasoningLevel }) {
  const count = level === "fast" ? 1 : level === "balanced" ? 2 : 3;
  return (
    <span className="spice-meter" aria-hidden="true">
      {[1, 2, 3].map((idx) => (
        <PepperIcon
          key={idx}
          size={12}
          tone={idx <= count ? (level === "deep" && idx === 3 ? "chili" : "purper") : "muted"}
        />
      ))}
    </span>
  );
}

const FORMAT_META: Record<
  DocumentFormat,
  { label: string; color: string; bg: string; border: string }
> = {
  pdf: {
    label: "PDF",
    color: "var(--fmt-pdf)",
    bg: "var(--fmt-pdf-bg)",
    border: "var(--fmt-pdf-border)",
  },
  docx: {
    label: "DOCX",
    color: "var(--fmt-docx)",
    bg: "var(--fmt-docx-bg)",
    border: "var(--fmt-docx-border)",
  },
  markdown: {
    label: "MD",
    color: "var(--fmt-md)",
    bg: "var(--fmt-md-bg)",
    border: "var(--fmt-md-border)",
  },
  txt: {
    label: "TXT",
    color: "var(--fmt-txt)",
    bg: "var(--fmt-txt-bg)",
    border: "var(--fmt-txt-border)",
  },
};

export function FormatPepperBadge({
  format = "pdf",
  suffix,
  className = "",
}: {
  format?: DocumentFormat | null;
  suffix?: string;
  className?: string;
}) {
  const meta = FORMAT_META[format || "pdf"] || FORMAT_META.pdf;
  return (
    <span
      className={`format-pepper-badge fmt-${format || "pdf"} ${className}`.trim()}
      style={{
        color: meta.color,
        backgroundColor: meta.bg,
        borderColor: meta.border,
      }}
    >
      <svg width="11" height="11" viewBox="0 0 16 16" fill="none" aria-hidden="true">
        <path d="M4 5C3 9 5 13.5 12 14C9 12 9 8.5 11 5C9.5 3.8 5.5 3.8 4 5Z" fill="currentColor" />
        <path
          d="M7.5 4.2C7.5 2.5 9 1.8 10.8 2"
          stroke="var(--calyx)"
          strokeWidth="1.7"
          strokeLinecap="round"
        />
      </svg>
      <span>{suffix ? `${meta.label} · ${suffix}` : meta.label}</span>
    </span>
  );
}
