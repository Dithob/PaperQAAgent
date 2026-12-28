import type { Metadata } from "next";
import { I18nProvider } from "../lib/i18n";
import "./globals.css";

export const metadata: Metadata = {
  title: "PaperQAAgent · 单篇论文精读与原文溯源工作台",
  description: "Single-paper reading workspace with hybrid retrieval, citation verification, and PDF bounding-box navigation",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN">
      <body>
        <I18nProvider>{children}</I18nProvider>
      </body>
    </html>
  );
}
