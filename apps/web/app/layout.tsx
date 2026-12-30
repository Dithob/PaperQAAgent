import type { Metadata } from "next";
import { I18nProvider } from "../lib/i18n";
import "./globals.css";

export const metadata: Metadata = {
  title: "Purper · 多卷辛辣追问，字字原位归源",
  description:
    "Purper — Local multi-format document reading & native citation-grounded QA workspace for PDF, Word (.docx), Markdown, and Text",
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
