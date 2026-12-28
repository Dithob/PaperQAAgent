"use client";

import { createContext, ReactNode, useCallback, useContext, useEffect, useMemo, useState } from "react";

export type Locale = "zh" | "en";

const LOCALE_STORAGE_KEY = "qaagent.locale.v1";

const messages = {
  zh: {
    workspaceSubtitle: "单篇论文精读与原文溯源工作台",
    tabLibrary: "文献库",
    tabAgent: "论文问答",
    tabReader: "PDF 原文",
    pagesUnit: "页",
    chunksUnit: "个片段",
    statusReady: "已就绪",
    statusParsing: "解析中",
    statusQueued: "排队中",
    statusFailed: "解析失败",
    statusMetadataOnly: "仅元数据",
    statusNoPaper: "未选论文",

    // SearchPanel
    uploadSectionTitle: "本地上传 PDF",
    uploadDropTitle: "拖拽 PDF 到此处，或点击选择文件",
    uploadDropHint: "支持可复制文字的 PDF（上限 25 MB），浏览器直接本地渲染",
    uploadSelectedFile: "已选文件",
    uploadClearFile: "清除",
    uploadOptionalTitle: "自定义论文标题（可选）",
    uploadButton: "上传并解析",
    uploadButtonBusy: "正在解析索引...",
    choosePdfFirst: "请先选择一个 PDF 文件。",
    uploadedReadyNotice: "PDF 已上传并完成分块索引，可以开始提问。",

    recentPapersTitle: "会话论文夹",
    recentPapersHint: "点击可快速切回本会话已加载的论文",
    currentBadge: "当前",

    searchSectionTitle: "多源学术检索",
    searchPlaceholder: "论文标题、关键词、DOI 或 arXiv...",
    searchQuickLabel: "试试：",
    sourceAll: "全部数据源",
    yearFromPlaceholder: "起始年份",
    yearToPlaceholder: "截止年份",
    pdfOnlyLabel: "仅含公开 PDF",
    searchResultsEmpty: "可通过上方上传本地 PDF，或检索 OpenAlex / arXiv 等公开文献后一键导入。",
    searchFoundNotice: (count: number) => `检索完成，共找到 ${count} 篇候选文献。`,
    searchFailedNotice: "文献检索失败，请检查网络或稍后重试。",
    importButton: "导入并解析",
    importingButton: "导入中...",
    importedReadyNotice: "文献已导入并完成 PDF 解析。",
    importedStatusNotice: (status: string) => `文献已导入（当前状态：${status}）`,
    citesSuffix: "次引用",
    pdfAvailableBadge: "含 PDF",

    // AgentChat
    agentEyebrow: "证据溯源问答 · Paper Agent",
    agentEmptyPaperTitle: "上传或导入一篇论文以开始精读",
    newSessionButton: "新对话",
    newSessionNotice: "已开启新的问答会话，可围绕当前论文继续提问。",
    sessionHistoryLabel: "历史会话",
    loadingHistory: "正在加载会话…",
    historyFailed: "会话加载失败，请重试。",
    emptyNoPaperHeading: "从回答直达原文页码与坐标",
    emptyNoPaperDesc: "上传一篇文本型 PDF，或在左侧检索并导入论文。系统按页保留文本块包围框，每条结论都可点击回到 PDF 原页核对实验条件。",
    emptyNoPaperStep1Title: "1. 导入单篇 PDF",
    emptyNoPaperStep1Desc: "拖拽上传本地论文，或从四大开放文献源导入",
    emptyNoPaperStep2Title: "2. 混合检索与引用校验",
    emptyNoPaperStep2Desc: "向量与词法联合召回，严格模式下自动核验页码引用",
    emptyNoPaperStep3Title: "3. 点击卡片核对原文",
    emptyNoPaperStep3Desc: "联动右侧 PDF.js 自动翻页并高亮对应证据段落",
    emptyUploadAction: "选择本地 PDF 开始体验",

    emptyReadyHeading: "围绕当前论文提问",
    emptyReadyDesc: "Agent 会先在当前论文内检索证据片段，再基于证据回答并校验页码引用。点击下方常见问题即可快速开始：",
    starterPrompts: [
      {
        label: "核心研究方法",
        prompt: "What methodology or experimental setup does this paper use?",
      },
      {
        label: "关键实验指标",
        prompt: "What was the retrieval precision?",
      },
      {
        label: "主要结论与贡献",
        prompt: "Summarize the key findings and main contributions of this paper.",
      },
      {
        label: "局限性与边界",
        prompt: "What limitations or failure cases are reported in this paper?",
      },
    ],

    roleUser: "提问",
    roleAgent: "Paper Agent",
    coverageLabel: (pct: string) => `证据覆盖 ${pct}%`,
    correctedBadge: "已按引用校验修正",
    correctedTooltip: "首次生成未通过严格引用校验，已自动修订或回退为可核验的证据摘要",
    readingEvidence: "正在检索论文证据并组织回答...",
    copyAnswer: "复制",
    copiedAnswer: "已复制",
    evidenceSectionLabel: (count: number) => `溯源证据片段（${count}） · 点击定位 PDF 原文`,
    scoreLabel: "相关度",
    locateInPdf: "定位原文",

    stepLabels: {
      planner: "检索规划",
      retrieve_passages: "原文召回",
      evidence_builder: "证据组装",
      answer_with_citations: "带引生成",
      citation_verifier: "引用校验",
      citation_revision: "引用修订",
    } as Record<string, string>,

    composerPlaceholderReady: "询问这篇论文的方法、实验指标、结论、局限，按 Enter 发送（Shift+Enter 换行）...",
    composerPlaceholderNoPaper: "请先在左侧或点击下方回形针上传一篇 PDF 论文...",
    modelFallbackLabel: "默认 / 本地回退",
    modelButtonTitle: "配置回答模型",
    reasoningFast: "快速 · Fast",
    reasoningBalanced: "均衡 · Balanced",
    reasoningDeep: "深度 · Deep",
    strictCitationsLabel: "严格引用校验",
    strictCitationsHint: "开启后要求回答必须包含有效证据页码，未通过时自动修订或回退为原文摘录",
    uploadQuickTitle: "上传本地 PDF",
    stopGenerating: "停止",
    sendButton: "发送",
    cancelledMessage: "已停止本次生成。",
    needPaperNotice: "请先搜索导入或上传一篇 PDF 论文。",
    paperNotReadyNotice: (status: string) => `当前论文暂不可问答（解析状态：${status}）。`,

    // PdfReader
    readerEmptyHeading: "PDF 原文阅读与证据定位",
    readerEmptyDesc: "上传或导入论文后，可在此高清阅读原文、自由缩放，并通过问答区的证据卡片一键定位到对应页码与段落框。",
    readerNoPdfHeading: "当前记录仅包含元数据",
    readerNoPdfDesc: "该文献暂无公开 PDF 文件，请尝试上传本地 PDF 版本以启用精读与问答。",
    readerErrorHeading: "无法加载该 PDF 文件",
    readerLoading: "正在渲染 PDF 页面...",
    pageJumpPrompt: "跳至页码",
    pageJumpGo: "跳转",
    fitWidthLabel: "适宽",
    fitPageLabel: "整页",
    activeHighlightBadge: (page: number) => `p.${page} 已定位`,

    // SettingsPanel
    settingsTitle: "模型与推理配置",
    settingsSubtitle: "可选接入云端或本地 Ollama 模型；未配置时自动使用确定性证据摘录",
    providerLabel: "模型服务商 (Provider)",
    presetModelLabel: "预设模型",
    customModelOption: "自定义模型 ID...",
    customModelInputLabel: "模型标识 (Model ID)",
    baseUrlLabel: "接口地址 (Base URL)",
    apiVersionLabel: "API 版本 (Azure)",
    apiKeyRequiredPlaceholder: "必填，仅保存在当前浏览器会话内存",
    apiKeyOptionalPlaceholder: "可选",
    showApiKey: "显示密钥",
    hideApiKey: "隐藏密钥",
    privacyNote: "安全说明：API Key 默认不会写入磁盘或 localStorage，刷新页面后自动清空。",
    privacyNotePersisted: "当前环境变量已启用本地持久化存储 API Key，请仅在个人受信任设备使用。",
    temperatureLabel: "采样温度 (Temperature)",
    maxTokensLabel: "最大输出 (Max Tokens)",
    stateActivePrefix: "已启用自定义模型：",
    stateFallback: "当前未填密钥：使用服务端默认配置或本地证据回退",
    testButton: "测试连通性",
    testingButton: "正在连接测试...",
    resetConfigButton: "恢复本地回退",
    resetConfigNotice: "已切换回服务端默认 / 本地证据回退模式。",
    testSuccessPrefix: "连接成功：",
    testFailPrefix: "连接失败：",
  },
  en: {
    workspaceSubtitle: "Single-Paper Reading & Citation-Grounded QA",
    tabLibrary: "Library",
    tabAgent: "Paper QA",
    tabReader: "PDF Reader",
    pagesUnit: "pages",
    chunksUnit: "chunks",
    statusReady: "ready",
    statusParsing: "parsing",
    statusQueued: "queued",
    statusFailed: "failed",
    statusMetadataOnly: "metadata only",
    statusNoPaper: "no paper",

    // SearchPanel
    uploadSectionTitle: "Upload Local PDF",
    uploadDropTitle: "Drop a PDF here, or click to browse",
    uploadDropHint: "Text-selectable PDF up to 25 MB · rendered directly in browser",
    uploadSelectedFile: "Selected",
    uploadClearFile: "Clear",
    uploadOptionalTitle: "Optional custom paper title",
    uploadButton: "Upload & Index",
    uploadButtonBusy: "Parsing & indexing...",
    choosePdfFirst: "Please choose a PDF file first.",
    uploadedReadyNotice: "PDF uploaded and indexed. Ready for questions.",

    recentPapersTitle: "Session Papers",
    recentPapersHint: "Switch between papers loaded in this session",
    currentBadge: "Active",

    searchSectionTitle: "Academic Search",
    searchPlaceholder: "Paper title, keywords, DOI, or arXiv ID...",
    searchQuickLabel: "Try:",
    sourceAll: "All sources",
    yearFromPlaceholder: "From year",
    yearToPlaceholder: "To year",
    pdfOnlyLabel: "Open-access PDF only",
    searchResultsEmpty: "Upload a local PDF above, or search across OpenAlex, Semantic Scholar, Crossref, and arXiv.",
    searchFoundNotice: (count: number) => `Found ${count} candidate papers.`,
    searchFailedNotice: "Search failed. Check network connection or try again.",
    importButton: "Import & Parse",
    importingButton: "Importing...",
    importedReadyNotice: "Paper imported and parsed.",
    importedStatusNotice: (status: string) => `Imported with status: ${status}`,
    citesSuffix: "cites",
    pdfAvailableBadge: "PDF",

    // AgentChat
    agentEyebrow: "Citation-Grounded QA · Paper Agent",
    agentEmptyPaperTitle: "Upload or import a paper to begin",
    newSessionButton: "New chat",
    newSessionNotice: "Started a fresh chat session for this paper.",
    sessionHistoryLabel: "Sessions",
    loadingHistory: "Loading conversation…",
    historyFailed: "Could not load conversation. Please try again.",
    emptyNoPaperHeading: "Trace every claim back to the source page",
    emptyNoPaperDesc: "Upload a text PDF or import from academic search. Chunks retain page numbers and bounding boxes so every cited answer jumps straight back to the original passage.",
    emptyNoPaperStep1Title: "1. Load a Single PDF",
    emptyNoPaperStep1Desc: "Drag & drop a local file or import from 4 academic indexes",
    emptyNoPaperStep2Title: "2. Hybrid Retrieval & Verification",
    emptyNoPaperStep2Desc: "Vector + lexical recall with strict page/claim citation checks",
    emptyNoPaperStep3Title: "3. Verify on Source Page",
    emptyNoPaperStep3Desc: "Click any evidence card or [p.X] tag to highlight the PDF",
    emptyUploadAction: "Choose a Local PDF",

    emptyReadyHeading: "Ask about this paper",
    emptyReadyDesc: "The agent retrieves passages from the selected paper, synthesizes an answer, and verifies page citations. Try a starter question:",
    starterPrompts: [
      {
        label: "Methodology",
        prompt: "What methodology or experimental setup does this paper use?",
      },
      {
        label: "Key Metric",
        prompt: "What was the retrieval precision?",
      },
      {
        label: "Main Findings",
        prompt: "Summarize the key findings and main contributions of this paper.",
      },
      {
        label: "Limitations",
        prompt: "What limitations or failure cases are reported in this paper?",
      },
    ],

    roleUser: "You",
    roleAgent: "Paper Agent",
    coverageLabel: (pct: string) => `Grounded ${pct}%`,
    correctedBadge: "Citation-verified fallback",
    correctedTooltip: "Initial generation failed strict citation verification and was revised or replaced by verified excerpts",
    readingEvidence: "Retrieving passages and verifying citations...",
    copyAnswer: "Copy",
    copiedAnswer: "Copied",
    evidenceSectionLabel: (count: number) => `Retrieved Evidence (${count}) · Click to locate in PDF`,
    scoreLabel: "score",
    locateInPdf: "Locate",

    stepLabels: {
      planner: "Query Plan",
      retrieve_passages: "Passage Recall",
      evidence_builder: "Evidence Pack",
      answer_with_citations: "Grounded Answer",
      citation_verifier: "Citation Check",
      citation_revision: "Auto Revision",
    } as Record<string, string>,

    composerPlaceholderReady: "Ask about methods, metrics, findings, or limitations... (Enter to send, Shift+Enter for newline)",
    composerPlaceholderNoPaper: "Upload or import a PDF paper first...",
    modelFallbackLabel: "Default / Local fallback",
    modelButtonTitle: "Configure LLM provider",
    reasoningFast: "Fast",
    reasoningBalanced: "Balanced",
    reasoningDeep: "Deep",
    strictCitationsLabel: "Strict citations",
    strictCitationsHint: "Require valid evidence page references; revise or fall back to excerpts if verification fails",
    uploadQuickTitle: "Upload local PDF",
    stopGenerating: "Stop",
    sendButton: "Send",
    cancelledMessage: "Generation stopped.",
    needPaperNotice: "Please upload or import a paper first.",
    paperNotReadyNotice: (status: string) => `Paper is not ready for QA yet (status: ${status}).`,

    // PdfReader
    readerEmptyHeading: "PDF Reader & Citation Inspector",
    readerEmptyDesc: "Select or upload a paper to inspect pages at high DPI and jump directly to cited bounding boxes.",
    readerNoPdfHeading: "Metadata only — no PDF attached",
    readerNoPdfDesc: "This record has bibliographic metadata without a PDF file. Upload a local PDF to enable reading and QA.",
    readerErrorHeading: "Could not open this PDF",
    readerLoading: "Rendering PDF page...",
    pageJumpPrompt: "Page",
    pageJumpGo: "Go",
    fitWidthLabel: "Fit width",
    fitPageLabel: "Fit page",
    activeHighlightBadge: (page: number) => `p.${page}`,

    // SettingsPanel
    settingsTitle: "LLM & Generation Settings",
    settingsSubtitle: "Connect a cloud provider or local Ollama; falls back to deterministic extractive answers otherwise",
    providerLabel: "Provider",
    presetModelLabel: "Preset Model",
    customModelOption: "Custom model ID...",
    customModelInputLabel: "Model ID",
    baseUrlLabel: "Base URL",
    apiVersionLabel: "API Version",
    apiKeyRequiredPlaceholder: "Required · kept in memory only",
    apiKeyOptionalPlaceholder: "Optional",
    showApiKey: "Show API key",
    hideApiKey: "Hide API key",
    privacyNote: "Privacy: API keys are kept in browser memory only by default and never written to localStorage.",
    privacyNotePersisted: "Key persistence is enabled via environment flag. Use only on a trusted personal device.",
    temperatureLabel: "Temperature",
    maxTokensLabel: "Max tokens",
    stateActivePrefix: "Active override: ",
    stateFallback: "No browser override · using server default or local extractive fallback",
    testButton: "Test Connection",
    testingButton: "Testing connection...",
    resetConfigButton: "Use Local Fallback",
    resetConfigNotice: "Switched back to server default / local extractive fallback.",
    testSuccessPrefix: "Connected: ",
    testFailPrefix: "Test failed: ",
  },
};

export type Messages = typeof messages.zh;

type I18nContextValue = {
  locale: Locale;
  setLocale: (next: Locale) => void;
  toggleLocale: () => void;
  t: Messages;
};

const I18nContext = createContext<I18nContextValue>({
  locale: "zh",
  setLocale: () => undefined,
  toggleLocale: () => undefined,
  t: messages.zh,
});

export function I18nProvider({ children }: { children: ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>("zh");

  useEffect(() => {
    document.documentElement.lang = locale === "zh" ? "zh-CN" : "en";
  }, [locale]);

  useEffect(() => {
    try {
      const saved = window.localStorage.getItem(LOCALE_STORAGE_KEY);
      if (saved === "zh" || saved === "en") {
        // eslint-disable-next-line react-hooks/set-state-in-effect
        setLocaleState(saved);
      }
    } catch {
      // Ignore storage access errors in restricted webviews.
    }
  }, []);

  const setLocale = useCallback((next: Locale) => {
    setLocaleState(next);
    try {
      window.localStorage.setItem(LOCALE_STORAGE_KEY, next);
    } catch {
      // Ignore storage errors.
    }
  }, []);

  const toggleLocale = useCallback(() => {
    setLocaleState((current) => {
      const next: Locale = current === "zh" ? "en" : "zh";
      try {
        window.localStorage.setItem(LOCALE_STORAGE_KEY, next);
      } catch {
        // Ignore storage errors.
      }
      return next;
    });
  }, []);

  const value = useMemo<I18nContextValue>(
    () => ({
      locale,
      setLocale,
      toggleLocale,
      t: messages[locale],
    }),
    [locale, setLocale, toggleLocale]
  );

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n() {
  return useContext(I18nContext);
}

export function formatParseStatus(status: string | undefined | null, t: Messages): string {
  switch (status) {
    case "ready":
      return t.statusReady;
    case "parsing":
      return t.statusParsing;
    case "queued":
      return t.statusQueued;
    case "failed":
      return t.statusFailed;
    case "metadata_only":
      return t.statusMetadataOnly;
    default:
      return t.statusNoPaper;
  }
}
