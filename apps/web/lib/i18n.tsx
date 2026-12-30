"use client";

import { createContext, ReactNode, useCallback, useContext, useEffect, useMemo, useState } from "react";

export type Locale = "zh" | "en";

const LOCALE_STORAGE_KEY = "qaagent.locale.v1";

const messages = {
  zh: {
    workspaceSubtitle: "多卷辛辣追问 · 字字原位归源工作台",
    tabLibrary: "文档库",
    tabAgent: "原位问答",
    tabReader: "原文核查",
    pagesUnit: "页",
    sectionsUnit: "节",
    chunksUnit: "个片段",
    statusReady: "已就绪",
    statusParsing: "解析中",
    statusQueued: "排队中",
    statusFailed: "解析失败",
    statusMetadataOnly: "仅元数据",
    statusNoPaper: "未选文档",

    // SearchPanel
    uploadSectionTitle: "本地多格式上传",
    uploadDropTitle: "拖拽 PDF、Word、MD 或 TXT 到此处",
    uploadDropHint: "上限 25 MB · 自动保留页码 BBox、段落号或源码行号锚点",
    uploadSelectedFile: "已选文件",
    uploadClearFile: "清除",
    uploadOptionalTitle: "自定义文档标题（可选）",
    uploadButton: "上传并解析索引",
    uploadButtonBusy: "正在解析索引...",
    choosePdfFirst: "请先选择一个 PDF、Word (.docx)、Markdown 或 TXT 文档。",
    uploadedReadyNotice: "文档已上传并完成原位索引，可以开始追问。",

    recentPapersTitle: "会话文档夹",
    recentPapersHint: "点击可快速切回本会话已加载的文档",
    currentBadge: "当前",

    searchSectionTitle: "多源学术检索",
    searchPlaceholder: "论文标题、关键词、DOI 或 arXiv...",
    searchQuickLabel: "试试：",
    sourceAll: "全部数据源",
    yearFromPlaceholder: "起始年份",
    yearToPlaceholder: "截止年份",
    pdfOnlyLabel: "仅含公开 PDF",
    searchResultsEmpty: "可通过上方上传 PDF / Word / MD / TXT，或检索 OpenAlex / arXiv 等公开文献一键导入。",
    searchFoundNotice: (count: number) => `检索完成，共找到 ${count} 篇候选文献。`,
    searchFailedNotice: "文献检索失败，请检查网络或稍后重试。",
    importButton: "导入并解析",
    importingButton: "导入中...",
    importedReadyNotice: "文献已导入并完成 PDF 解析。",
    importedStatusNotice: (status: string) => `文献已导入（当前状态：${status}）`,
    citesSuffix: "次引用",
    pdfAvailableBadge: "含 PDF",

    // AgentChat
    agentEyebrow: "多格式原位溯源问答 · PURPER AGENT",
    agentEmptyPaperTitle: "上传 PDF、Word 或笔记文档，交给 Purper 追问",
    newSessionButton: "新对话",
    newSessionNotice: "已开启新的问答会话，可围绕当前文档继续提问。",
    sessionHistoryLabel: "历史会话",
    loadingHistory: "正在加载会话…",
    historyFailed: "会话加载失败，请重试。",
    emptyNoPaperHeading: "拒绝温吞摘要，让每一条结论原位归源",
    emptyNoPaperDesc: "把 PDF 论文、Word 报告 (.docx)、Markdown 或 TXT 笔记交给 Purper。系统按格式保留页码包围框、章节段落或行号区间，每句结论均可一键回到原文位置核对。",
    emptyNoPaperStep1Title: "1. 投喂多格式文档",
    emptyNoPaperStep1Desc: "支持本地 PDF / DOCX / MD / TXT，或从四大文献源导入",
    emptyNoPaperStep2Title: "2. 混合召回与溯源护盾",
    emptyNoPaperStep2Desc: "向量与词法混合检索，严格核验页码、段落或行号锚点",
    emptyNoPaperStep3Title: "3. 一键回跳原文位置",
    emptyNoPaperStep3Desc: "自动联动右侧 PDF 画布或结构化文档视图高亮证据",
    emptyUploadAction: "选择本地文档开始体验",

    emptyReadyHeading: "用辛辣追问切入当前文档要害",
    emptyReadyDesc: "Purper 会在当前文档内检索证据片段并严格校验原位引用锚点。点击下方犀利提问卡片即可开始：",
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
    docStarterPrompts: [
      {
        label: "核心论点与结论",
        prompt: "这份文档最核心的结论或主张是什么？请附带原文位置。",
      },
      {
        label: "关键指标与数据",
        prompt: "文档中汇报了哪些关键数值、表格指标或量化条件？",
      },
      {
        label: "前提假设与边界",
        prompt: "文档中提到了哪些限定条件、适用边界或实施前提？",
      },
      {
        label: "风险与待办事项",
        prompt: "文档指出了哪些潜在风险、未决问题或局限性？",
      },
    ],

    roleUser: "提问",
    roleAgent: "Purper",
    coverageLabel: (pct: string) => `证据覆盖 ${pct}%`,
    correctedBadge: "已按溯源护盾修正",
    correctedTooltip: "首次生成未通过严格引用校验，已自动修订或回退为可核验的原位证据摘要",
    runDetails: "执行记录",
    followUpFocus: "本轮追问",
    historyCount: (n: number) => "会话历史 " + n + " 条",
    passagesFound: (n: number) => n + " 个片段",
    readOnlyPreview: "阅读预览（不切换问答文档）",
    previewHint: "仅预览，问答仍针对原文档",
    returnToSource: "返回问答文档",
    formatPrevious: "把上轮回答整理成表格",
    formatButton: "转为表格",
    readingEvidence: "Purper 正在检索原位证据并校验引用锚点...",
    copyAnswer: "复制",
    copiedAnswer: "已复制",
    evidenceSectionLabel: (count: number) => `溯源证据片段（${count}） · 点击回跳原文位置`,
    scoreLabel: "相关度",
    locateInPdf: "定位原文",

    stepLabels: {
      project_retrieval: "逐篇检索",
      compare_documents: "综合文档证据",
      search_document: "检索文档",
      analyze_document: "多维分析",
      summarize_document: "提取章节要点",
      extract_method: "提取方法与创新",
      extract_experiment: "提取实验信息",
      check_evidence: "检查证据覆盖",
      supplement_search: "补充检索",
      identify_research_gaps: "从局限性提炼研究问题",
      check_comparability: "检查指标可比性",
      verify_citations: "核对文档与引用",
      format_history: "整理上轮回答",
      memory: "长期记忆",
      clarify: "确认追问对象",
      planner: "检索规划",
      retrieve_passages: "原文召回",
      evidence_builder: "锚点组装",
      answer_with_citations: "带引生成",
      citation_verifier: "溯源校验",
      citation_revision: "引用修订",
    } as Record<string, string>,

    composerPlaceholderReady: "向 Purper 追问核心指标、前提边界、章节细节或局限，按 Enter 发送（Shift+Enter 换行）...",
    composerPlaceholderNoPaper: "请先在左侧或点击下方按钮上传 PDF / Word / MD / TXT 文档...",
    modelFallbackLabel: "默认 / 本地回退",
    modelButtonTitle: "配置回答模型",
    reasoningFast: "速览 · Mild",
    reasoningBalanced: "均衡 · Crisp",
    reasoningDeep: "深挖 · Sharp",
    strictCitationsLabel: "严格溯源",
    strictCitationsHint: "开启严格溯源护盾后，要求回答必须包含有效证据页码/段落/行号，未通过时自动修订或回退为原文摘录",
    uploadQuickTitle: "上传本地文档 (PDF / DOCX / MD / TXT)",
    stopGenerating: "停止",
    sendButton: "发送",
    cancelledMessage: "已停止本次生成。",
    needPaperNotice: "请先上传或导入一篇文档。",
    paperNotReadyNotice: (status: string) => `当前文档暂不可问答（解析状态：${status}）。`,

    // Readers
    readerEmptyHeading: "多格式原文阅读与原位核查",
    readerEmptyDesc: "上传 PDF、Word (.docx)、Markdown 或 TXT 后，可在此直接审阅原文，并通过问答证据卡片一键定位到对应页码包围框、段落或行号区间。",
    readerNoPdfHeading: "当前记录仅包含元数据",
    readerNoPdfDesc: "该文献暂无公开全文文件，请上传本地版本以启用原位阅读与问答。",
    readerErrorHeading: "无法加载该文档文件",
    readerLoading: "正在渲染文档视图...",
    pageJumpPrompt: "跳至页码",
    pageJumpGo: "跳转",
    fitWidthLabel: "适宽",
    fitPageLabel: "整页",
    activeHighlightBadge: (page: number) => `p.${page} 已定位`,
    activeAnchorBadge: (label: string) => `${label} 已定位`,
    structOutlineAll: "全部章节概览",
    structFontSmaller: "缩小字号",
    structFontLarger: "放大字号",

    // SettingsPanel
    settingsTitle: "Purper 模型与推理配置",
    settingsSubtitle: "可选接入云端或本地 Ollama 模型；未配置时自动使用零密钥确定性证据摘录",
    providerLabel: "模型服务商 (Provider)",
    presetModelLabel: "预设模型",
    customModelOption: "自定义模型 ID...",
    customModelInputLabel: "模型标识 (Model ID)",
    baseUrlLabel: "接口地址 (Base URL)",
    apiVersionLabel: "API 版本 (Azure)",
    apiKeyRequiredPlaceholder: "请输入 API Key（必填）",
    apiKeyOptionalPlaceholder: "可选",
    showApiKey: "显示密钥",
    hideApiKey: "隐藏密钥",
    rememberApiKey: "在此浏览器记住 API Key",
    privacyNote: "模型和接口地址会自动保存。刷新后需重新输入密钥。仅在个人设备上勾选，密钥将以明文保存。",
    privacyNotePersisted: "密钥以明文保存在此浏览器中，重启后自动恢复。取消勾选即可删除已保存的密钥。",
    storageError: "无法读写浏览器存储。更改可能丢失，旧密钥也可能仍在。请检查网站存储权限。",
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
    workspaceSubtitle: "Spice Up Any Doc · Native Citation-Grounded QA",
    tabLibrary: "Library",
    tabAgent: "Purper QA",
    tabReader: "Source",
    pagesUnit: "pages",
    sectionsUnit: "parts",
    chunksUnit: "chunks",
    statusReady: "ready",
    statusParsing: "parsing",
    statusQueued: "queued",
    statusFailed: "failed",
    statusMetadataOnly: "metadata only",
    statusNoPaper: "no doc",

    // SearchPanel
    uploadSectionTitle: "Upload Multi-Format Doc",
    uploadDropTitle: "Drop PDF, Word (.docx), MD, or TXT",
    uploadDropHint: "Up to 25 MB · preserves page BBox, paragraph, or line anchors",
    uploadSelectedFile: "Selected",
    uploadClearFile: "Clear",
    uploadOptionalTitle: "Optional custom document title",
    uploadButton: "Upload & Index",
    uploadButtonBusy: "Parsing & indexing...",
    choosePdfFirst: "Please choose a PDF, Word (.docx), Markdown, or TXT file first.",
    uploadedReadyNotice: "Document uploaded and indexed. Ready for sharp questions.",

    recentPapersTitle: "Session Documents",
    recentPapersHint: "Switch between documents loaded in this session",
    currentBadge: "Active",

    searchSectionTitle: "Academic Search",
    searchPlaceholder: "Paper title, keywords, DOI, or arXiv ID...",
    searchQuickLabel: "Try:",
    sourceAll: "All sources",
    yearFromPlaceholder: "From year",
    yearToPlaceholder: "To year",
    pdfOnlyLabel: "Open-access PDF only",
    searchResultsEmpty: "Upload a local PDF / DOCX / MD / TXT above, or search across OpenAlex, Semantic Scholar, Crossref, and arXiv.",
    searchFoundNotice: (count: number) => `Found ${count} candidate papers.`,
    searchFailedNotice: "Search failed. Check network connection or try again.",
    importButton: "Import & Parse",
    importingButton: "Importing...",
    importedReadyNotice: "Paper imported and parsed.",
    importedStatusNotice: (status: string) => `Imported with status: ${status}`,
    citesSuffix: "cites",
    pdfAvailableBadge: "PDF",

    // AgentChat
    agentEyebrow: "Native Grounded QA · PURPER AGENT",
    agentEmptyPaperTitle: "Hand a PDF, Word doc, or note to Purper",
    newSessionButton: "New chat",
    newSessionNotice: "Started a fresh chat session for this document.",
    sessionHistoryLabel: "Sessions",
    loadingHistory: "Loading conversation…",
    historyFailed: "Could not load conversation. Please try again.",
    emptyNoPaperHeading: "Skip the fluff. Trace every claim to its native anchor.",
    emptyNoPaperDesc: "Drop a PDF paper, Word (.docx) draft, Markdown note, or TXT log. Purper retains page bounding boxes, paragraph numbers, and exact line ranges so every cited claim jumps straight to the source.",
    emptyNoPaperStep1Title: "1. Feed Any Doc Format",
    emptyNoPaperStep1Desc: "Local PDF / DOCX / MD / TXT or 4 academic paper indexes",
    emptyNoPaperStep2Title: "2. Hybrid Recall & Shield",
    emptyNoPaperStep2Desc: "Vector + lexical search with strict native anchor verification",
    emptyNoPaperStep3Title: "3. Inspect Native Source",
    emptyNoPaperStep3Desc: "Click [p.X], [¶Y], or [Lstart-end] to highlight the exact passage",
    emptyUploadAction: "Choose a Local Document",

    emptyReadyHeading: "Pepper this document with sharp questions",
    emptyReadyDesc: "Purper retrieves evidence chunks and verifies native anchors before answering. Try a sharp starter prompt:",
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
    docStarterPrompts: [
      {
        label: "Core Claims",
        prompt: "What are the primary conclusions or proposals in this document?",
      },
      {
        label: "Key Metrics & Data",
        prompt: "What quantitative metrics, table figures, or benchmarks are reported?",
      },
      {
        label: "Conditions & Scope",
        prompt: "What assumptions, constraints, or scope boundaries are specified?",
      },
      {
        label: "Risks & Open Issues",
        prompt: "What limitations, risks, or unresolved action items are noted?",
      },
    ],

    roleUser: "You",
    roleAgent: "Purper",
    coverageLabel: (pct: string) => `Grounded ${pct}%`,
    correctedBadge: "Grounding-shield fallback",
    correctedTooltip: "Initial generation failed strict citation verification and was revised or replaced by verified excerpts",
    runDetails: "Run details",
    followUpFocus: "Following up on",
    historyCount: (n: number) => n + (n === 1 ? " message in history" : " messages in history"),
    passagesFound: (n: number) => n + (n === 1 ? " passage" : " passages"),
    readOnlyPreview: "Reader preview (keeps chat document)",
    previewHint: "Preview only. Chat scope unchanged.",
    returnToSource: "Back to chat document",
    formatPrevious: "Format the previous answer as a table",
    formatButton: "Make table",
    readingEvidence: "Purper is retrieving passages and verifying native anchors...",
    copyAnswer: "Copy",
    copiedAnswer: "Copied",
    evidenceSectionLabel: (count: number) => `Grounded Evidence (${count}) · Click to locate in source`,
    scoreLabel: "score",
    locateInPdf: "Locate",

    stepLabels: {
      project_retrieval: "Search documents",
      compare_documents: "Synthesize findings",
      search_document: "Search document",
      analyze_document: "Analyze document",
      summarize_document: "Extract section highlights",
      extract_method: "Extract methods",
      extract_experiment: "Extract experiments",
      check_evidence: "Check evidence coverage",
      supplement_search: "Targeted search",
      identify_research_gaps: "Identify research questions",
      check_comparability: "Check metric comparability",
      verify_citations: "Verify source citations",
      format_history: "Format previous answer",
      memory: "Memory",
      clarify: "Clarify reference",
      planner: "Query Plan",
      retrieve_passages: "Passage Recall",
      evidence_builder: "Anchor Pack",
      answer_with_citations: "Grounded Answer",
      citation_verifier: "Shield Check",
      citation_revision: "Auto Revision",
    } as Record<string, string>,

    composerPlaceholderReady: "Ask Purper about metrics, assumptions, sections, or limitations... (Enter to send, Shift+Enter for newline)",
    composerPlaceholderNoPaper: "Upload a PDF, Word (.docx), Markdown, or TXT file first...",
    modelFallbackLabel: "Default / Local fallback",
    modelButtonTitle: "Configure LLM provider",
    reasoningFast: "Mild · Fast",
    reasoningBalanced: "Crisp · Balanced",
    reasoningDeep: "Sharp · Deep",
    strictCitationsLabel: "Strict shield",
    strictCitationsHint: "Require valid page/paragraph/line anchors; revise or fall back to excerpts if verification fails",
    uploadQuickTitle: "Upload local document (PDF / DOCX / MD / TXT)",
    stopGenerating: "Stop",
    sendButton: "Send",
    cancelledMessage: "Generation stopped.",
    needPaperNotice: "Please upload or import a document first.",
    paperNotReadyNotice: (status: string) => `Document is not ready for QA yet (status: ${status}).`,

    // Readers
    readerEmptyHeading: "Multi-Format Source Reader & Anchor Inspector",
    readerEmptyDesc: "Select or upload a PDF, Word (.docx), Markdown, or TXT file to inspect the source and jump directly to cited bounding boxes, paragraphs, or line spans.",
    readerNoPdfHeading: "Metadata only — no source file attached",
    readerNoPdfDesc: "This record has bibliographic metadata without a full-text file. Upload a local file to enable reading and QA.",
    readerErrorHeading: "Could not open this document",
    readerLoading: "Rendering source view...",
    pageJumpPrompt: "Page",
    pageJumpGo: "Go",
    fitWidthLabel: "Fit width",
    fitPageLabel: "Fit page",
    activeHighlightBadge: (page: number) => `p.${page}`,
    activeAnchorBadge: (label: string) => label,
    structOutlineAll: "All sections",
    structFontSmaller: "Smaller text",
    structFontLarger: "Larger text",

    // SettingsPanel
    settingsTitle: "Purper LLM & Generation Settings",
    settingsSubtitle: "Connect a cloud provider or local Ollama; falls back to zero-key deterministic extractive answers otherwise",
    providerLabel: "Provider",
    presetModelLabel: "Preset Model",
    customModelOption: "Custom model ID...",
    customModelInputLabel: "Model ID",
    baseUrlLabel: "Base URL",
    apiVersionLabel: "API Version",
    apiKeyRequiredPlaceholder: "Enter API key (required)",
    apiKeyOptionalPlaceholder: "Optional",
    showApiKey: "Show API key",
    hideApiKey: "Hide API key",
    rememberApiKey: "Remember API key in this browser",
    privacyNote: "Model and endpoint are saved automatically. Re-enter the key after reload or check this box to store it in plain text on a trusted device.",
    privacyNotePersisted: "This browser stores the key in plain text and restores it on restart. Uncheck to remove the saved key.",
    storageError: "Browser storage unavailable. Changes may be lost and old keys may remain. Check site permissions.",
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
