# PaperQAAgent

[English](README.md) | [简体中文](README.zh-CN.md)

PaperQAAgent is a local-first paper research workspace for searching papers, importing or uploading PDFs, reading page-level evidence, and asking citation-grounded questions about one paper at a time.

> Status: runnable MVP for local evaluation and continued development.

## Highlights

- Search real bibliographic sources: OpenAlex, Semantic Scholar, Crossref, and arXiv.
- Deduplicate results and report the status of each source independently.
- Import papers by DOI, arXiv ID, Semantic Scholar ID, OpenAlex ID, or PDF URL.
- Upload local PDFs and store them under `storage/pdfs/`.
- Extract pages, text, sections, and bounding boxes with PyMuPDF.
- Retrieve relevant chunks with configurable embeddings, hybrid vector/lexical search, and page-linked evidence.
- Ask questions within the current paper and receive page-linked evidence cards.
- Open citations in the PDF reader and highlight the approximate evidence region.
- Use a local evidence-summary fallback or configure an LLM provider per request.
- Resize or hide the paper library and PDF reader around the chat-first Agent workspace.

## Current scope

The current Agent scope is `current_paper`. It does not yet provide multi-paper comparison, paper-library synthesis, accounts, multi-tenancy, permissions, billing, Google Scholar search, OCR for scanned PDFs, or full visual understanding of tables, formulas, and figures.

## How the workflow works

```text
Search or upload
      -> metadata normalization and deduplication
      -> PDF download/storage
      -> PyMuPDF page and text-block parsing
      -> chunks, bounding boxes, and configured embeddings
      -> hybrid retrieval for the current paper
      -> evidence packet
      -> LLM answer or local fallback
      -> page citations and PDF navigation
```

The answerer receives retrieved evidence excerpts, not the full PDF by default. PDF text is treated as untrusted input, and the LLM prompt instructs the model to ignore instructions embedded in paper text.

## Quick start

### Requirements

- Python 3.11 or newer
- Node.js 20.9 or newer for the Next.js 16 frontend (Turbopack is the default bundler)
- Docker Desktop only if PostgreSQL persistence is needed

### 1. Create local configuration

Run this from the repository root:

```powershell
# PowerShell
Copy-Item .env.example .env

# macOS/Linux
cp .env.example .env
```

The default `STORAGE_BACKEND=memory` requires no database. Paper metadata, chunks, sessions, and answers are kept in memory; files under `storage/pdfs/` may remain after a restart. PDF indexing uses the configured embedding provider; the default is Alibaba Cloud `qwen3.7-text-embedding` (1024 dimensions), which needs `EMBEDDING_API_KEY`.

### 2. Start the API

In a terminal:

```powershell
cd apps/api
python -m pip install -e ".[dev]"
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### 3. Start the web app

In a second terminal:

```powershell
cd apps/web
npm install
npm run dev -- --hostname 127.0.0.1 --port 3000
```

Open:

| Service | URL |
| --- | --- |
| Web workspace | `http://127.0.0.1:3000` |
| API documentation | `http://127.0.0.1:8000/docs` |
| Health check | `http://127.0.0.1:8000/health` |

## Optional PostgreSQL storage

Start the database service:

```powershell
docker compose up -d db
```

Set these values in the root `.env` before starting the API:

```env
STORAGE_BACKEND=postgres
DATABASE_URL=postgresql://qaagent:qaagent@localhost:5432/qaagent
```

The schema starts in [`infra/init.sql`](infra/init.sql), and incremental changes are applied from `infra/migrations/` during API startup. Migration `002_embedding_1024.sql` changes the active pgvector schema to 1024 dimensions (matching `qwen3.7-text-embedding`) and marks existing ready papers for reindexing. The Compose file also defines Redis for future integrations; the current application does not require Redis to run.

To rebuild one paper after an embedding model or schema migration:

```powershell
cd apps/api
.\.venv\Scripts\qaagent-reindex.exe <paper-uuid>
```

## Embedding configuration

The `qwen` provider uses the official DashScope native text-embedding endpoint;
the other remote providers speak the OpenAI-compatible `v1/embeddings`
interface. Switching is a `.env` change plus a reindex of existing papers:

| Provider | `EMBEDDING_PROVIDER` | Default base URL | Notes |
| --- | --- | --- | --- |
| Alibaba Cloud DashScope (Qwen) | `qwen` | `https://dashscope.aliyuncs.com/api/v1/services/embeddings/text-embedding/text-embedding` | Default. Native DashScope API with Bearer key; `qwen3.7-text-embedding` (1024 dims, verified live) or `text-embedding-v4` |
| OpenAI | `openai` | `https://api.openai.com/v1` | Key falls back to `OPENAI_API_KEY` |
| SiliconFlow | `siliconflow` | `https://api.siliconflow.cn/v1` | `Qwen3-Embedding-4B` / `BAAI/bge-m3` (Matryoshka); set `EMBEDDING_DIMENSIONS` to the model's supported dimension |
| Zhipu GLM | `zhipu` | `https://open.bigmodel.cn/api/paas/v4` | `embedding-3` supports 256/512/1024/2048; 1024 matches the current schema |
| OpenRouter | `openrouter` | `https://openrouter.ai/api/v1` | `qwen3-embedding-8b` supports Matryoshka dimensions |
| Custom OpenAI-compatible | `custom_openai` | `EMBEDDING_BASE_URL` | Azure, vLLM, one-api proxies, etc. |
| Ollama (local) | `ollama` | `http://localhost:11434` | No API key required |

Relevant environment variables:

```env
EMBEDDING_PROVIDER=qwen
EMBEDDING_MODEL=qwen3.7-text-embedding
EMBEDDING_BASE_URL=
EMBEDDING_API_KEY=
EMBEDDING_DIMENSIONS=1024
```

- `EMBEDDING_DIMENSIONS` must match the pgvector column (`vector(1024)` in
  `infra/migrations/002_embedding_1024.sql`). Models with a different native
  dimension require a schema migration and full reindex.
- DashScope requests are automatically capped at 10 texts per request to stay
  within the API row limit (`qwen3.7-text-embedding`: 20, `text-embedding-v3/v4`: 10).
- `EMBEDDING_BASE_URL` for `qwen`: leave empty (or set the DashScope host root) to use the native text-embedding endpoint; pointing it at a `/v1` or `compatible-mode` endpoint switches to OpenAI-compatible mode.
- `qwen3.7-text-embedding` is verified live to return **1024 dimensions**, even though some vendor docs list 1536; the provider validates the configured dimension and the default schema is `vector(1024)`.

### Local deployment with Ollama

1. Start [Ollama](https://ollama.com) and pull a model:

   ```powershell
   ollama pull qwen3-embedding:4b
   ```

2. Configure the API:

   ```env
   EMBEDDING_PROVIDER=ollama
   EMBEDDING_MODEL=qwen3-embedding:4b
   EMBEDDING_DIMENSIONS=1024
   ```

3. Reindex existing papers with `qaagent-reindex <paper-uuid>`.

`qwen3-embedding:4b` is Matryoshka-trained and can emit exactly
`EMBEDDING_DIMENSIONS`; the `dimensions` request parameter is passed
automatically when the installed `langchain-ollama` supports it (Ollama
servers from 0.11 onward).
Older Ollama versions ignore the parameter, so use a model whose native
dimension matches the schema (e.g. `bge-m3` at 1024 with a migration) or
upgrade Ollama.

## LLM configuration

The web settings panel supports:

- OpenAI and Azure OpenAI
- Anthropic Claude and Google Gemini
- DeepSeek, Qwen / DashScope, Moonshot / Kimi, Zhipu GLM, Doubao / Volcano Ark,
  Tencent Hunyuan, MiniMax, SiliconFlow, StepFun, xAI Grok, and Mistral
- OpenRouter, Ollama / Local, and custom OpenAI-compatible endpoints

Current default models per provider (verified against vendor docs / OpenRouter as of Aug 2026):

| Provider | Default model |
| --- | --- |
| OpenAI | `gpt-5.6-terra` |
| Anthropic | `claude-sonnet-5` |
| Google Gemini | `gemini-3.1-pro` |
| DeepSeek | `deepseek-v4-flash` |
| Qwen / DashScope | `qwen3.7-plus` |
| Moonshot / Kimi | `kimi-k3` |
| Zhipu GLM | `glm-5.2` |
| Doubao / Volcano Ark | `doubao-seed-2-1-pro` |
| Tencent Hunyuan | `hunyuan-turbos-latest` |
| MiniMax | `MiniMax-M3` |
| SiliconFlow | `deepseek-ai/DeepSeek-V3` |
| StepFun | `step-3.7-flash` |
| xAI Grok | `grok-4.5` |
| Mistral | `mistral-large-latest` |
| OpenRouter | `openai/gpt-5.6-terra` |
| Ollama / Local | `qwen3:8b` |

Browser-configured API keys are stored in `localStorage` and sent to the API only with the current question. The backend does not persist the key in the database or Agent run payload. For local development, `OPENAI_API_KEY` and `OPENAI_CHAT_MODEL` can also provide a server-side fallback.

For a server-side default LLM of any provider, set these in `.env` (they are
used when the web client does not send an `llm_config`):

```env
LLM_PROVIDER=qwen
LLM_MODEL=qwen3.7-plus
LLM_API_KEY=sk-...
LLM_BASE_URL=
LLM_API_VERSION=
```

`LLM_PROVIDER` accepts the same ids as the settings panel (`deepseek`, `qwen`,
`zhipu`, `doubao`, `hunyuan`, `minimax`, `siliconflow`, `stepfun`, `xai`,
`mistral`, `moonshot`, `openrouter`, `ollama`, ...). `LLM_MODEL` defaults to
the provider's default model, and `LLM_PROVIDER=openai` falls back to
`OPENAI_API_KEY`/`OPENAI_CHAT_MODEL`.
Without an available answer provider, the Agent returns a local evidence-summary answer. Real PDF indexing requires the configured embedding provider; use `EMBEDDING_PROVIDER=hash` only for explicit offline tests. Answers stream by default: the client sends `stream: true`, the Agent emits `token` events while the provider generates, and `final` carries the verified answer.

Retrieval needs the same embedding provider on both sides. The in-memory backend embeds every query with the configured provider, and falls back to the deterministic local hash embedding only when that provider cannot be built (for example a missing `EMBEDDING_API_KEY`), logging a warning because remotely indexed chunks are then reachable by keyword matching alone. Switching `EMBEDDING_PROVIDER`, `EMBEDDING_MODEL` or `EMBEDDING_DIMENSIONS` therefore invalidates existing vectors: restart with `STORAGE_BACKEND=memory` and re-upload, or run `qaagent-reindex` per paper with PostgreSQL.

## Agent and retrieval behavior

The Agent pipeline is implemented in `apps/api/app/services/paper_agent.py` and includes planning, retrieval, evidence construction, answering, citation verification, persistence, and SSE events.

| Reasoning level | Default top-k | Retrieval behavior |
| --- | ---: | --- |
| `fast` | 5 | Search with the original question |
| `balanced` | 8 | Add method, result, evidence, conclusion, and limitation terms |
| `deep` | 12 | Add broader abstract, method, experiment, analysis, limitation, and conclusion terms |

`balanced` and `deep` expand only the lexical half of the query: the embedding always sees the original question, while the keyword term gets the method/results/conclusion vocabulary. This is still lightweight term expansion, not LLM query rewriting, sub-question planning, or reranking.

Citation verification runs in two modes. When the provider returns the structured grounded-answer JSON, verification is claim-level: every claim must reference chunk ids from the current evidence packet. When the provider returns prose, verification is page-level and only checks that cited pages appear in the evidence packet. In strict mode a failed check triggers one revision request; if the revision also fails, the answer is replaced by a verifiable evidence summary and `corrected` is set on the response. `confidence` reports evidence coverage — the share of the returned answer that is tied to retrieved evidence — rather than a model-reported probability.

## API surface

### Papers and PDFs

```text
GET  /api/papers/search?q=&year_from=&year_to=&source=&has_pdf=&limit=
POST /api/papers/import
POST /api/papers/upload
GET  /api/papers/{paper_id}
GET  /api/papers/{paper_id}/chunks?query=&limit=
POST /api/papers/{paper_id}/ask
```

### Agent sessions and streaming events

```text
POST /api/agent/chat/stream
GET  /api/agent/sessions?paper_id={paper_id}
GET  /api/agent/sessions/{session_id}/messages
```

The Agent stream emits `run_started`, `tool_started`, `tool_finished`, `token`, `final`, and `error`. `token` events are provisional — the text is replaced by the verified answer in `final`. Providers that reject streaming (or return nothing) fall back to one non-streaming request, so the same client flag works everywhere.

### Settings and health

```text
GET  /api/settings/llm/providers
POST /api/llm/test
GET  /health
```

FastAPI's interactive API documentation is available at `http://127.0.0.1:8000/docs` after the API starts.

## Repository layout

```text
PaperQAAgent/
  apps/api/                 FastAPI backend
    app/api/                HTTP routes
    app/models/             Pydantic request and response models
    app/services/           search, import, PDF, retrieval, Agent, LLM, and storage services
    tests/                  backend unit and API tests
  apps/web/                 Next.js frontend
    app/page.tsx            chat-first workspace layout
    components/             search, Agent chat, PDF reader, and settings panels
    lib/                    browser API client and TypeScript types
  infra/init.sql            PostgreSQL + pgvector schema
  infra/migrations/         versioned SQL migrations (schema_migrations)
  storage/pdfs/             local PDF object directory
  docs/USAGE.zh-CN.md       detailed Chinese usage guide
  README.md                 English project overview
  README.zh-CN.md           Chinese project overview
  Assistant.md              maintained developer handoff and project memory
```

## Development and verification

Backend checks:

```powershell
cd apps/api
python -m compileall app tests
python -m pytest
ruff check app tests
```

The backend suite provisions its own temporary directory under `apps/api/.pytest-tmp/` (git-ignored) instead of using the pytest `tmp_path` fixture, because sandboxed or ACL-hardened environments do not allow writes into `tempfile`-created directories.

Frontend checks:

```powershell
cd apps/web
npm run lint
npm run typecheck
npm run build
```

## Project documentation

- [Chinese README](README.zh-CN.md)
- [Detailed Chinese usage guide](docs/USAGE.zh-CN.md)
- [Developer handoff and project memory](Assistant.md)
- [Database schema](infra/init.sql)

## Known limitations and next priorities

- The PDF reader renders a PDF.js text layer over the canvas, so text selection and copying work; in-page search and fit-to-selection are still missing.
- Scanned PDFs do not have an OCR fallback.
- Tables, formulas, images, and captions are parsed only at a basic level.
- Production indexing defaults to `qwen3.7-text-embedding` via the DashScope native endpoint (verified live at 1024 dimensions). Changing the embedding model requires a full reindex, and changing `EMBEDDING_DIMENSIONS` requires a pgvector schema migration (`infra/migrations/002_embedding_1024.sql`). The in-memory backend keeps vectors in process, so they are lost on restart, and it can only score queries with the provider that is currently configured.
- `deepagents` is intentionally not included. `PaperChatAgent` remains the explicit workflow orchestrator for the current single-paper scope.
- The Agent supports only `current_paper`; paper-library and cross-paper workflows are future scope.
- PostgreSQL migrations are applied from `infra/migrations/` during API startup. The migration chain has not been verified against a live database in this repository yet.
- `eslint` is pinned to the 9.x line because the `eslint-plugin-react` bundled with `eslint-config-next` 16 is not yet compatible with ESLint 10. `react-hooks/set-state-in-effect` is downgraded to a warning for four pre-existing state-sync patterns.

The recommended next work is a reranker plus section-aware retrieval, claim entailment checking (a grounded chunk still does not prove it entails the claim), run cancellation/retry/recovery, and eventually paper-library scope.
