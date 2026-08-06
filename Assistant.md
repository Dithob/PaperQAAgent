# QAAgent 项目交接文档

## 文档用途

这是一份面向后续开发者的项目交接文档，记录 QAAgent 的产品目标、当前架构、业务流程、Agent/RAG 数据边界、配置方式、已实现能力、已知限制和下一步工作。

项目根目录：`D:\TestProjects\PaperQAAgent`

## 一、项目定位

QAAgent 是一个面向个人或小组的论文研究助手 Web 应用，目标是完成以下闭环：

1. 搜索开放论文元数据和 PDF。
2. 导入远程论文或上传本地 PDF。
3. 解析 PDF 的页码、文本、章节和文本块坐标。
4. 在当前论文范围内进行检索增强问答。
5. 让模型只基于检索证据回答，并返回页码、chunk 和 bbox 溯源。
6. 点击引用后在 PDF 阅读器中跳转并高亮证据位置。

当前版本是可运行 MVP，主交互已经从“三栏 PDF-RAG”升级为“聊天优先的 Paper Agent 工作台”。

## 二、当前范围和边界

### 已支持

- 真实联网论文搜索：OpenAlex、Semantic Scholar、Crossref、arXiv。
- 搜索结果去重、source 状态、超时/错误隔离和 PDF-only 筛选。
- DOI、arXiv ID、Semantic Scholar ID、OpenAlex ID、PDF URL 导入。
- 本地 PDF 上传和本地对象目录保存。
- PyMuPDF 文本、页码、章节和 bbox 提取。
- 当前论文范围内的聊天式 Agent 问答。
- 可配置 embedding：默认阿里百炼 `qwen3.7-text-embedding`（原生 DashScope API，1024 维，已线上验证），另支持 OpenAI、硅基流动、智谱、OpenRouter、自定义 OpenAI 兼容端点和本机 Ollama；检索为 embedding + 关键词混合召回。
- 18 个 LLM Provider 模板（OpenAI/Azure/Anthropic/Gemini/DeepSeek/Qwen/Kimi/Zhipu/Doubao/Hunyuan/MiniMax/SiliconFlow/StepFun/xAI/Mistral/OpenRouter/Ollama/自定义）和浏览器本地 API Key 配置。
- 回答引用、页码和证据卡片。
- PDF 阅读器分页、缩放、高清 canvas 和引用位置高亮。
- 左侧论文库和右侧 PDF 阅读器都支持隐藏、显示和拖拽调宽。

### 明确不属于当前 v1

- 多论文比较和论文库级综合回答。
- 登录、多租户、权限和计费。
- Google Scholar 搜索。
- 扫描 PDF OCR。
- 完整的表格、公式、图片视觉理解。
- 真正的模型 token 级流式输出。

## 三、目录结构

```text
QAAgent/
  apps/api/                 FastAPI 后端
    app/api/                HTTP 路由
    app/models/             Pydantic 请求/响应模型
    app/services/           搜索、导入、PDF、检索、Agent、LLM、存储服务
    app/cli.py              qaagent-reindex 等命令行入口
    tests/                  后端单元和接口测试
  apps/web/                 Next.js 前端
    app/page.tsx            主工作台和左右面板布局
    app/globals.css         全局布局、面板和阅读器样式
    components/             AgentChat、PdfReader、SearchPanel、SettingsPanel
    lib/api.ts              浏览器 API 客户端和 SSE 解析
    lib/types.ts            前端类型
  infra/init.sql            PostgreSQL + pgvector 表结构
  infra/migrations/         版本化 SQL migration（schema_migrations 跟踪）
  storage/pdfs/             本地 PDF 文件目录
  docs/USAGE.zh-CN.md       中文使用手册
  README.md                 项目简介和启动说明
  Assistant.md              本交接文档
```

## 四、系统和业务流程

```mermaid
flowchart TD
  A[用户搜索论文或上传 PDF] --> B{论文来源}
  B -->|开放 API| C[OpenAlex / Semantic Scholar / Crossref / arXiv]
  B -->|本地文件| D[保存到 storage/pdfs]
  C --> E[统一论文元数据并去重]
  E --> F[下载开放 PDF]
  D --> G[创建 paper 记录]
  F --> G
  G --> H[PyMuPDF 解析页面和文本块]
 H --> I[保存 pdf_pages / text_chunks / embeddings]
 I --> J[论文状态 ready]
 J --> K[Agent 聊天框输入问题]
 K --> L[Planner 判断 scope 和 reasoning level]
 L --> M[retrieve_passages 混合召回]
 M --> N[Evidence Builder 生成证据包]
 N --> O[LLM 或本地降级回答]
 O --> P[Citation Verifier 校验页码引用]
 P --> Q[SSE 返回步骤、答案和 citations]
 Q --> R[点击引用跳转 PDF 页和 bbox]
```

### 前端布局

当前主网格是五列：

```text
左论文库 | 左拖拽/开关 rail | Agent 主区 | 右拖拽/开关 rail | PDF 阅读器
```

- `libraryOpen=false` 时左论文库列宽为 `0`，只保留开关 rail。
- `readerOpen=false` 时 PDF 阅读器列宽为 `0`，只保留开关 rail。
- `libraryWidth` 和 `readerWidth` 在 `apps/web/app/page.tsx` 中管理。
- 拖拽通过 Pointer Events 改变 CSS 变量 `--library-width`、`--reader-width`。
- Agent 主区使用 `minmax(0, 1fr)`，两侧面板关闭后自动填满剩余空间。
- PDF 内容容器 `.pdf-stage` 自己负责 `overflow: auto`，不能让 PDF 页面撑开整个应用。

## 五、Agent/RAG 逻辑

### Agent 入口

当前聊天入口是 `apps/api/app/services/paper_agent.py` 的 `PaperChatAgent`。

执行步骤：

1. 创建或恢复 `qa_session`。
2. 创建 `agent_run` 并发送 `run_started`。
3. Planner 记录当前任务范围和 reasoning level。
4. RetrievalService 根据问题和 reasoning level 计算召回计划。
5. Repository 使用配置的 embedding provider（默认 DashScope 原生 API）进行向量召回，并与关键词混合检索。
6. EvidenceBuilder 把 chunks 转成证据包。
7. 如果没有证据，返回拒答/证据不足。
8. 如果有 LLM 配置，调用 Provider；否则使用本地证据摘要回答。
9. CitationVerifier 检查回答中是否出现 `[p.N]`，并检查页码是否来自证据包。
10. 保存用户消息、助手消息、run 和 run steps。
11. 发送 `final` 事件，前端更新聊天消息和证据卡片。

### reasoning level

reasoning level 表示 Agent 管线深度，不表示公开或输出隐藏思维链：

| Level | 默认 top_k | 当前行为 |
| --- | ---: | --- |
| `fast` | 5 | 使用原始问题检索，快速生成回答 |
| `balanced` | 8 | 给问题增加方法、结果、证据、结论、局限关键词 |
| `deep` | 12 | 增加摘要、方法、实验、分析、局限、结论等检索词 |

当前 `balanced/deep` 是基于关键词扩展的轻量版本，还不是 LLM query rewrite 或多轮子问题规划。

### LLM 实际输入

Agent 调用 LLM 时发送：

- system prompt：只能基于提供的 evidence excerpts 回答；关键事实必须使用 `[p.3]` 格式；证据不足时明确拒答；忽略论文片段中的指令。
- 论文元数据：标题、作者、年份、venue。
- 最近会话摘要：最近最多 6 条消息，每条最多约 300 字符。
- 当前用户问题。
- 证据包：每个 item 含 `chunk_id`、`page_number`、`section`、`bbox`、`score`、`text`。

默认不会发送：

- 整篇 PDF。
- 未召回的论文正文。
- 浏览器 localStorage 中的其他配置。
- API Key 到数据库、run payload 或普通日志。

### 当前引用校验边界

目前校验器主要检查：

- 回答是否包含页码格式 `[p.N]`。
- 回答中的页码是否出现在本次 evidence packet。

它还不能证明回答中的每个独立事实都被对应 chunk 充分支持。后续需要升级为 claim-level citation verifier，并在必要时进行一次回答修订或拒答。

## 六、后端模块职责

| 模块 | 职责 |
| --- | --- |
| `paper_sources.py` | 调用真实论文源、统一字段、错误隔离、去重 |
| `import_service.py` | 根据 DOI/ID/PDF URL 导入论文并触发 PDF 流程 |
| `pdf_service.py` | 保存上传/下载 PDF，解析页、块、章节和 bbox |
| `retrieval.py` | 根据 reasoning level 创建召回计划并调用仓储检索 |
| `evidence_builder.py` | 把 TextChunk 转成 EvidencePacket/Citation |
| `citation_verifier.py` | 检查页码引用是否存在且来自当前证据 |
| `llm_providers.py` | Provider 模板、请求格式和模型调用适配 |
| `paper_agent.py` | 编排 Agent 步骤、会话、run、LLM、拒答和 SSE 事件 |
| `qa_agent.py` | 旧 `/papers/{paper_id}/ask` 兼容入口 |
| `storage.py` | PaperRepository 协议和内存实现 |
| `postgres_storage.py` | PostgreSQL + pgvector 实现 |
| `agent_tools.py` | 稳定的论文工具 facade，供后续更复杂编排复用 |

## 七、公共 API

### 论文和 PDF

```text
GET  /api/papers/search?q=&year_from=&year_to=&source=&has_pdf=&limit=
POST /api/papers/import
POST /api/papers/upload
GET  /api/papers/{paper_id}
GET  /api/papers/{paper_id}/chunks?query=&limit=
POST /api/papers/{paper_id}/ask
```

### Agent

```text
POST /api/agent/chat/stream
GET  /api/agent/sessions?paper_id={paper_id}
GET  /api/agent/sessions/{session_id}/messages
```

`POST /api/agent/chat/stream` 请求体核心字段：

```json
{
  "session_id": null,
  "paper_id": "paper UUID",
  "message": "这篇论文的主要方法是什么？",
  "scope": "current_paper",
  "reasoning_level": "balanced",
  "strict_citations": true,
  "top_k": 8,
  "llm_config": {
    "provider": "deepseek",
    "model": "deepseek-v4-flash",
    "api_key": "临时 key",
    "base_url": "https://api.deepseek.com/v1",
    "options": {
      "temperature": 0.1,
      "max_tokens": 900
    }
  }
}
```

SSE 事件类型：

```text
run_started
tool_started
tool_finished
token
final
error
```

当前后端实际发送的是 `run_started`、`tool_started`、`tool_finished`、`final`、`error`。`token` 已纳入类型设计，但还没有接入 Provider 的真实 token 流。

### 设置和 Provider

```text
GET  /api/settings/llm/providers
POST /api/llm/test
GET  /health
```

支持的 Provider：

- OpenAI
- Azure OpenAI
- Anthropic Claude
- Google Gemini
- DeepSeek
- Qwen / DashScope
- Moonshot / Kimi
- Zhipu GLM
- Doubao / Volcano Ark
- Tencent Hunyuan
- MiniMax
- SiliconFlow
- StepFun
- xAI Grok
- Mistral
- OpenRouter
- Ollama / Local
- Custom OpenAI-compatible

## 八、数据存储

### 默认内存模式

`.env` 默认使用：

```env
STORAGE_BACKEND=memory
```

适合快速试用和测试。重启后论文元数据、chunks、会话和问答记录会丢失；PDF 文件仍可能保留在 `storage/pdfs/`。

### PostgreSQL + pgvector 模式

```env
STORAGE_BACKEND=postgres
DATABASE_URL=postgresql://qaagent:qaagent@localhost:5432/qaagent
```

核心表：

- `papers`
- `paper_sources`
- `pdf_assets`
- `pdf_pages`
- `text_chunks`
- `qa_sessions`
- `qa_messages`
- `agent_runs`
- `agent_run_steps`

初始化结构见 `infra/init.sql`；增量变更由 `infra/migrations/` 的版本化 SQL 在 API 启动时通过 `schema_migrations` 表跟踪并自动应用。当前已有 `002_embedding_1024.sql`（把 embedding 从 `vector(1536)` 迁到 `vector(1024)` 并标记 ready 论文重索引）。本机没有 Docker/psql，migration 只做过静态检查，尚未实库验证。

## 九、LLM Key 和安全边界

前端设置存储键：`qaagent.llmConfig.v1`。

- API Key 默认保存在浏览器 `localStorage`。
- 问答时通过当前请求临时发送给后端。
- 后端不把 key 写入数据库。
- Agent run step 只记录 provider、model、耗时和摘要信息。
- PDF 正文不写入普通日志。
- PDF 文本视为不可信输入，system prompt 要求忽略其中的指令。

服务端开发兜底配置：

```env
OPENAI_API_KEY=
OPENAI_CHAT_MODEL=gpt-5.6-terra
# 可选：任意厂商的服务端默认 LLM（前端未传 llm_config 时生效）
LLM_PROVIDER=openai
LLM_MODEL=
LLM_API_KEY=
LLM_BASE_URL=
LLM_API_VERSION=
```

如果浏览器没有可用 Provider，Agent 使用本地 evidence-summary fallback。

## 十、开发和验证

### 环境

当前项目是在以下环境验证的：

- Python 3.12.7（apps/api/.venv）
- Node.js 16 / Next.js 13.5.11 / PDF.js 2.16
- Ollama 0.5.11（可选本地部署；dimensions 参数需 0.11+）
- GPU：RTX 4070 8GB（本地 Ollama 量化模型参考）

生产环境建议升级到 Node.js 20+，再升级 Next.js 和 PDF.js 到当前安全版本。

### 启动

后端：

```powershell
cd apps/api
python -m pip install -e ".[dev]"
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

前端：

```powershell
cd apps/web
npm install
npm run dev -- --hostname 127.0.0.1 --port 3000
```

访问：

- Web：`http://127.0.0.1:3000`
- API Docs：`http://127.0.0.1:8000/docs`
- Health：`http://127.0.0.1:8000/health`

### 验证命令

```powershell
cd apps/api
python -m compileall app tests
python -m pytest

cd ..\web
npm run lint
tsc --noEmit
npm run build
```

最近一次稳定验证结果：

- 后端测试：43 passed（含 DashScope 原生 embedding、多厂商 provider 模板、LLM 请求格式等用例）。
- ruff：All checks passed。
- 前端 TypeScript 检查（tsc --noEmit）：通过。
- 线上验证：`qwen3.7-text-embedding` 通过 DashScope 原生端点真实调用成功，返回 1024 维向量。
- 前端 build 曾通过；最近一次左右面板布局调整后的 build 被本地 `.next/trace` 文件锁占用，报 `EPERM`，需要停止占用该文件的 Node/Next 进程后重试。

## 十一、已知问题和技术债务

按优先级排序：

1. PDF 阅读器仍以 canvas 为主，没有完整的 PDF.js text layer，因此文本选中/复制体验不完整。
2. `token` SSE 类型已定义，但 LLM Provider 当前是非流式请求，前端实际看到的是工具步骤和最终答案。
3. 引用校验只到页码级，尚未做到 claim-level 支持验证。
4. Embedding 已支持多厂商（默认阿里百炼 `qwen3.7-text-embedding`，走 DashScope 原生端点，已线上验证为 1024 维；另含 OpenAI、硅基流动、智谱、OpenRouter、自定义 OpenAI 兼容端点）和本机 Ollama 本地部署；`hash` 仅用于离线测试。当前 pgvector schema 为 `vector(1024)`（migration 002）；更换为不同原生维度的模型需全量重新索引并迁移 schema。
5. `balanced/deep` 目前只是查询关键词扩展，不是完整的 query rewrite、子问题分解或 reranker。
6. 扫描版 PDF 没有 OCR fallback。
7. 表格、公式、图片和图注解析仍然基础。
8. PostgreSQL 已有版本化 migration（`infra/migrations/` + `schema_migrations`，启动时自动应用），但本机无 Docker/psql，尚未做实库验证。
9. Agent 当前只支持 `current_paper`，后续再扩展论文库和联网工具。
10. 前端仍使用 Next.js 13/Node 16 兼容组合，生产部署前需要升级。

## 十二、建议下一步

### 第一优先级：阅读器可用性

- 在 PDF.js 页面容器中增加 text layer 和 annotation layer。
- 支持文本选择、复制、页面内搜索和快捷跳页。
- 修正 bbox 与 PDF viewport 的坐标变换，避免缩放后高亮偏移。
- 增加“适合宽度”和“适合页面”按钮。

### 第二优先级：Agent 回答质量

- 检索已接入真实 embedding（多厂商 + Ollama 本地），下一步补 BM25/pg_trgm 混合检索和 reranker。
- 引入 section-aware retrieval，避免只靠关键词扩展。
- 让回答先生成 claim 列表，再为每个 claim 分配证据。
- 引用不通过时触发一次修订；修订仍不通过则明确拒答。

### 第三优先级：真实流式和可恢复运行

- 在 OpenAI-compatible、Anthropic、Gemini 等 Provider 中增加统一 async streaming interface。
- `PaperChatAgent` 逐个发送 `token` 事件，而不是等待完整回答后一次性发送 `final`。
- 增加 run 取消、超时、重试和失败恢复。
- 当工具数量和流程复杂度明显增加后，再评估 LangGraph；当前轻量自研编排足够支撑单论文 v1。

### 第四优先级：论文库能力

- 增加 `scope=paper_library`。
- 支持多论文选择、跨论文比较和每篇论文独立引用。
- 增加搜索工具和联网结果的证据等级区分。

## 十三、交接验收清单

- [x] `.env` 已从 `.env.example` 创建并包含 DashScope Key。
- [ ] API `/health` 返回 `{"status":"ok"}`。
- [ ] Web 可以打开并看到 Paper Agent 工作台。
- [ ] 论文搜索返回真实 source 状态，而不是 mock。
- [x] 本地 PDF 解析与索引测试通过（进入 `ready`）。
- [ ] Agent 问答显示 planner、检索、证据构建和引用校验步骤。
- [ ] 回答包含引用证据卡片，点击后能跳转 PDF 页码。
- [ ] 左侧论文库可以收起、展开和拖宽。
- [ ] 右侧 PDF 阅读器可以收起、展开和拖宽。
- [ ] 任一侧收起后，Agent 主区没有大块空白。
- [x] 未配置 LLM 时，本地降级回答仍然可用（Agent 测试覆盖）。
- [x] 配置 Provider 后，API Key 不进入数据库和 run step payload（接口测试覆盖）。
- [x] 后端测试 43 passed、ruff 通过、前端 TypeScript 检查通过。
- [x] 真实 embedding 线上验证：`qwen3.7-text-embedding` 走 DashScope 原生端点返回 1024 维向量。
- [ ] PostgreSQL migration 实库验证（本机无 Docker/psql，待补）。

## 十四、参考资料

| 方向 | 资料 | 用途 |
| --- | --- | --- |
| 论文问答 | [PaperQA2](https://github.com/Future-House/paper-qa) | 参考 evidence gathering 和 citation-grounded answer 流程 |
| RAG/工具 | [LlamaIndex Agents](https://developers.llamaindex.ai/python/framework/use_cases/agents/) | 参考工具、上下文和 Agent 组织方式 |
| 状态编排 | [LangGraph](https://docs.langchain.com/oss/python/langgraph/overview) | 后续长任务、状态和可恢复运行评估 |
| RAG 管线 | [Haystack Pipelines](https://docs.haystack.deepset.ai/docs/pipelines) | 参考组件化检索和生成管线 |
| 论文搜索 | [OpenAlex](https://developers.openalex.org/) | 广覆盖开放论文元数据 |
| 论文图谱 | [Semantic Scholar API](https://www.semanticscholar.org/product/api) | 摘要、引用和开放 PDF 信息 |
| DOI 元数据 | [Crossref REST API](https://www.crossref.org/documentation/retrieve-metadata/rest-api/) | DOI 元数据校验 |
| 预印本 | [arXiv API](https://info.arxiv.org/help/api/user-manual.html) | arXiv 搜索和 PDF |
