# PaperQAAgent

[English](README.md) | 简体中文

PaperQAAgent 是一个本地优先的论文研究工作台，用于搜索论文、导入或上传 PDF、阅读带页码的证据，并围绕单篇论文进行有引用依据的问答。

> 当前状态：可运行的 MVP，面向本地试用、功能验证和后续开发。

## 主要能力

- 搜索真实论文元数据源：OpenAlex、Semantic Scholar、Crossref 和 arXiv。
- 结果去重，并独立展示每个数据源的状态。
- 支持通过 DOI、arXiv ID、Semantic Scholar ID、OpenAlex ID 或 PDF URL 导入论文。
- 上传本地 PDF，并保存到 `storage/pdfs/`。
- 使用 PyMuPDF 提取页码、文本、章节和文本块坐标。
- 使用可配置 embedding（默认 qwen3.7-text-embedding）与关键词重叠进行相关片段召回。
- 在当前论文范围内提问，并返回带页码的证据卡片。
- 点击引用后跳转 PDF 对应页面，并高亮证据的大致位置。
- 可以使用本地证据摘要降级回答，也可以按请求配置 LLM Provider。
- 以聊天优先的 Agent 工作区为中心，支持收起或拖拽调整论文库和 PDF 阅读器。

## 当前范围

当前 Agent 只支持 `current_paper` 范围。暂不包含多论文比较、论文库综合回答、登录、多租户、权限、计费、Google Scholar 搜索、扫描版 PDF OCR，以及表格、公式和图片的完整视觉理解。

## 工作流程

```text
搜索或上传
      -> 论文元数据统一与去重
      -> 下载或保存 PDF
      -> PyMuPDF 解析页面和文本块
      -> 创建 chunks、bbox 和本地 embedding
      -> 在当前论文内混合召回
      -> 构建 evidence packet
      -> LLM 回答或本地降级回答
      -> 返回页码引用并跳转 PDF
```

默认只向模型发送召回到的证据片段，不发送整篇 PDF。PDF 文本被视为不可信输入，LLM system prompt 会要求模型忽略论文正文中包含的指令。

## 快速开始

### 环境要求

- Python 3.11 或更高版本
- 当前 Next.js 13 组合可使用 Node.js 16 或更高版本
- 只有在需要 PostgreSQL 持久化时才需要 Docker Desktop
- 生产部署建议使用 Node.js 20+，并升级到当前有安全修复的前端依赖版本

### 1. 创建本地配置

在项目根目录执行：

```powershell
Copy-Item .env.example .env
```

默认 `STORAGE_BACKEND=memory`，不需要数据库即可运行。论文元数据、chunks、会话和回答保存在内存中；`storage/pdfs/` 下的 PDF 文件在重启后可能仍然保留。

### 2. 启动后端

在一个终端中执行：

```powershell
cd apps/api
python -m pip install -e ".[dev]"
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### 3. 启动前端

在第二个终端中执行：

```powershell
cd apps/web
npm install
npm run dev -- --hostname 127.0.0.1 --port 3000
```

访问地址：

| 服务 | 地址 |
| --- | --- |
| Web 工作台 | `http://127.0.0.1:3000` |
| API 文档 | `http://127.0.0.1:8000/docs` |
| 健康检查 | `http://127.0.0.1:8000/health` |

## 可选的 PostgreSQL 存储

启动数据库：

```powershell
docker compose up -d db
```

启动后端前，在项目根目录 `.env` 中设置：

```env
STORAGE_BACKEND=postgres
DATABASE_URL=postgresql://qaagent:qaagent@localhost:5432/qaagent
```

数据库结构见 [`infra/init.sql`](infra/init.sql)。当前项目使用初始化 SQL，还没有版本化 migration 系统。Compose 文件同时定义了 Redis，供后续缓存或后台任务接入；当前应用运行不依赖 Redis。

## Embedding 配置

`qwen` provider 使用阿里云百炼官方的原生 text-embedding 端点；其余远端 provider 走 OpenAI 兼容的 `v1/embeddings` 接口。切换模型通常只需改 `.env` 并重新索引已有论文：

| Provider | `EMBEDDING_PROVIDER` | 默认 base URL | 说明 |
| --- | --- | --- | --- |
| 阿里云百炼（Qwen） | `qwen` | `https://dashscope.aliyuncs.com/api/v1/services/embeddings/text-embedding/text-embedding` | 默认。使用百炼原生 embedding API（Bearer Key）；`qwen3.7-text-embedding`（1024 维，已线上验证）或 `text-embedding-v4` |
| OpenAI | `openai` | `https://api.openai.com/v1` | Key 缺省回退到 `OPENAI_API_KEY` |
| 硅基流动 | `siliconflow` | `https://api.siliconflow.cn/v1` | `Qwen3-Embedding-4B` 支持 1536 维；`BAAI/bge-m3` 是 1024 维 |
| 智谱 GLM | `zhipu` | `https://open.bigmodel.cn/api/paas/v4` | `embedding-3` 支持 256/512/1024/2048，不支持 1536 |
| OpenRouter | `openrouter` | `https://openrouter.ai/api/v1` | `qwen3-embedding-8b` 支持 1536 维 |
| 自定义 OpenAI 兼容 | `custom_openai` | `EMBEDDING_BASE_URL` | Azure、vLLM、one-api 代理等 |
| Ollama（本地） | `ollama` | `http://localhost:11434` | 不需要 API Key |

相关环境变量：

```env
EMBEDDING_PROVIDER=qwen
EMBEDDING_MODEL=qwen3.7-text-embedding
EMBEDDING_BASE_URL=
EMBEDDING_API_KEY=
EMBEDDING_DIMENSIONS=1024
```

- `EMBEDDING_DIMENSIONS` 必须与 pgvector 列一致（`infra/migrations/002_embedding_1024.sql` 中是 `vector(1024)`）。使用原生维度不同的模型需要迁移 schema 并全量重新索引。
- 阿里百炼单请求有行数上限（`qwen3.7-text-embedding` 20 条、`text-embedding-v3/v4` 10 条），代码会自动把 DashScope 请求按每批 10 条拆分。

### 本地部署（Ollama）

1. 启动 [Ollama](https://ollama.com) 并拉取模型：

   ```powershell
   ollama pull qwen3-embedding:4b
   ```

2. 配置 API：

   ```env
   EMBEDDING_PROVIDER=ollama
   EMBEDDING_MODEL=qwen3-embedding:4b
   EMBEDDING_DIMENSIONS=1024
   ```

3. 用 `qaagent-reindex <paper-uuid>` 重新索引已有论文。

`qwen3-embedding:4b` 是 Matryoshka 训练模型，可以精确输出 `EMBEDDING_DIMENSIONS`；安装的 `langchain-ollama` 支持 `dimensions` 参数时会自动传递（Ollama 0.11 起支持）。旧版 Ollama 会忽略该参数，此时请选择原生维度与 schema 一致的模型，或升级 Ollama。

## LLM 配置

前端设置面板支持：

- OpenAI 和 Azure OpenAI
- Anthropic Claude 和 Google Gemini
- DeepSeek、Qwen / DashScope、Moonshot / Kimi、智谱 GLM、火山方舟 Doubao、
  腾讯混元 Hunyuan、MiniMax、硅基流动 SiliconFlow、阶跃星辰 StepFun、
  xAI Grok 和 Mistral
- OpenRouter、Ollama / Local 和自定义 OpenAI-compatible 服务

各厂商当前默认模型（已对照厂商文档 / OpenRouter，2026-08）：

| Provider | 默认模型 |
| --- | --- |
| OpenAI | `gpt-5.6-terra` |
| Anthropic | `claude-sonnet-5` |
| Google Gemini | `gemini-3.1-pro` |
| DeepSeek | `deepseek-v4-flash` |
| Qwen / DashScope | `qwen3.7-plus` |
| Moonshot / Kimi | `kimi-k3` |
| 智谱 GLM | `glm-5.2` |
| 火山方舟 Doubao | `doubao-seed-2-1-pro` |
| 腾讯混元 Hunyuan | `hunyuan-turbos-latest` |
| MiniMax | `MiniMax-M3` |
| 硅基流动 SiliconFlow | `deepseek-ai/DeepSeek-V3` |
| 阶跃星辰 StepFun | `step-3.7-flash` |
| xAI Grok | `grok-4.5` |
| Mistral | `mistral-large-latest` |
| OpenRouter | `openai/gpt-5.6-terra` |
| Ollama / Local | `qwen3:8b` |

在浏览器中配置的 API Key 保存在 `localStorage`，只随当前问答请求临时发送给后端。后端不会把 key 保存到数据库或 Agent run payload。本地开发还可以使用 `OPENAI_API_KEY` 和 `OPENAI_CHAT_MODEL` 作为服务端兜底配置。

服务端默认 LLM 也可以用 `LLM_PROVIDER` / `LLM_MODEL` / `LLM_API_KEY` / `LLM_BASE_URL` 配置任意厂商（前端未传 `llm_config` 时生效），取值与设置面板一致；`LLM_PROVIDER=openai` 时 Key 回退到 `OPENAI_API_KEY`。
没有可用 Provider 时，Agent 会使用本地证据摘要回答。当前 Provider 调用不是实时 token 流式请求：SSE 接口会发送 Agent 步骤和最终答案，`token` 事件仅为未来的 token 级流式输出保留。

## Agent 与检索行为

Agent 管线位于 `apps/api/app/services/paper_agent.py`，包含规划、检索、证据构建、回答、引用校验、持久化和 SSE 事件。

| reasoning level | 默认 top-k | 当前检索行为 |
| --- | ---: | --- |
| `fast` | 5 | 使用原始问题检索 |
| `balanced` | 8 | 增加方法、结果、证据、结论和局限关键词 |
| `deep` | 12 | 增加摘要、方法、实验、分析、局限和结论等关键词 |

当前 `balanced` 和 `deep` 是轻量关键词扩展，不是 LLM query rewrite、子问题规划或 reranker。引用校验目前只到页码级：检查引用页是否来自本次 evidence packet，但还不能证明每个独立事实都被对应片段充分支持。

## API 入口

### 论文和 PDF

```text
GET  /api/papers/search?q=&year_from=&year_to=&source=&has_pdf=&limit=
POST /api/papers/import
POST /api/papers/upload
GET  /api/papers/{paper_id}
GET  /api/papers/{paper_id}/chunks?query=&limit=
POST /api/papers/{paper_id}/ask
```

### Agent 会话和流式接口

```text
POST /api/agent/chat/stream
GET  /api/agent/sessions?paper_id={paper_id}
GET  /api/agent/sessions/{session_id}/messages
```

当前 Agent stream 会发送 `run_started`、`tool_started`、`tool_finished`、`final` 和 `error`。`token` 已加入公开事件模型，但当前非流式 Provider 不会发送该事件。

### 设置和健康检查

```text
GET  /api/settings/llm/providers
POST /api/llm/test
GET  /health
```

后端启动后，可以在 `http://127.0.0.1:8000/docs` 打开 FastAPI 交互式 API 文档。

## 目录结构

```text
PaperQAAgent/
  apps/api/                 FastAPI 后端
    app/api/                HTTP 路由
    app/models/             Pydantic 请求和响应模型
    app/services/           搜索、导入、PDF、检索、Agent、LLM 和存储服务
    tests/                  后端单元测试和接口测试
  apps/web/                 Next.js 前端
    app/page.tsx            聊天优先的工作台布局
    components/             搜索、Agent、PDF 阅读器和设置面板
    lib/                    浏览器 API 客户端和 TypeScript 类型
  infra/init.sql            PostgreSQL + pgvector 表结构
  infra/migrations/         版本化 SQL 迁移（schema_migrations 跟踪）
  storage/pdfs/             本地 PDF 对象目录
  docs/USAGE.zh-CN.md       详细中文使用手册
  README.md                 英文项目说明
  README.zh-CN.md           中文项目说明
  Assistant.md              持续维护的开发交接文档和项目记忆
```

## 开发和验证

后端：

```powershell
cd apps/api
python -m compileall app tests
python -m pytest
ruff check app tests
```

前端：

```powershell
cd apps/web
npm run lint
npx tsc --noEmit
npm run build
```

## 项目文档

- [English README](README.md)
- [详细中文使用手册](docs/USAGE.zh-CN.md)
- [开发交接文档和项目记忆](Assistant.md)
- [数据库结构](infra/init.sql)

## 已知限制与后续重点

- PDF 阅读器目前以 canvas 为主，没有完整的 PDF.js text layer，文本选择和复制体验不完整。
- 扫描版 PDF 没有 OCR fallback。
- 表格、公式、图片和图注的解析能力仍然基础。
- PDF 索引默认使用 `qwen3.7-text-embedding`（阿里百炼）；更换模型需要全量重新索引，修改 `EMBEDDING_DIMENSIONS` 还需要迁移 pgvector schema。
- Agent 目前只支持 `current_paper`，论文库和跨论文流程属于后续范围。
- PostgreSQL 目前没有版本化 migration 流程。
- 前端仍使用兼容 Node 16 的 Next.js/PDF.js 组合，存在旧依赖风险，生产部署前需要升级。

建议的下一步是补充 PDF.js text layer、增强 hybrid retrieval 和 claim-level 引用校验、接入真正的 async token streaming、增加 run 取消/重试/恢复，最后再扩展论文库范围。
