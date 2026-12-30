# <img src="docs/brand/purper-mark.svg" width="34" align="absmiddle" alt="Purper" /> Purper 2.0

> **Purple Pepper for Documents — Spice up any doc. Ground every answer.** *(Upgraded from PaperQAAgent)*

<p>
  <img src="https://img.shields.io/badge/Purper-v2.0_Grounded_QA-5E2D91" alt="Purper 2.0" />
  <img src="https://img.shields.io/badge/Formats-PDF_%7C_DOCX_%7C_MD_%7C_TXT-C83E5B" alt="Multi-Format Support" />
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" alt="Python 3.12" />
  <img src="https://img.shields.io/badge/FastAPI-PyMuPDF_%2B_OOXML-009688?logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Next.js_16-React_19-000000?logo=next.js&logoColor=white" alt="Next.js 16 & React 19" />
  <img src="https://img.shields.io/badge/Offline_Demo-Zero_API_Key-1F8268" alt="Offline Ready" />
  <img src="https://img.shields.io/badge/Tests-Pytest_%2B_Playwright-2E283E" alt="Pytest & Playwright" />
</p>

**[简体中文](README.zh-CN.md)** · **[Delivery Index](docs/README.md)** · **[Architecture Diagrams](docs/diagrams/README.md)** · **[Evaluation](evaluation/README.md)** · **[Changelog](CHANGELOG.md)**

**Purper 2.0** is a bilingual workspace for asking questions about a document or comparing up to 12 selected documents in a research project. Select a citation in the answer to see the original PDF passage, Word paragraph or table, or a range of lines in a Markdown or text file. Switch documents from the library and review the evidence for each conversation. Open **Memory** below the composer to review, edit, or delete research interests, technical preferences and study history. Memories stay in the current project or document unless you add a personal entry. Use PostgreSQL to retain them across server restarts. Research requests show a live plan with per-document searches, targeted follow-up searches for evidence gaps, metric checks and citation verification.

**No API key is required** for local retrieval and excerpts. Academic search, remote models and PostgreSQL persistence are optional.

![The answer cites page 2, where the PDF shows 87 percent and a 74 percent baseline](docs/screenshots/03-citation-en.png)

The screenshots show the local Purper 2.0 build. The toolbar switches themes and interface languages. Source text and existing answers retain their original language. [Project guide in Chinese](docs/08-project-intro/项目介绍与面试手册.md) · [Original v1.0.0 snapshot](https://github.com/Dithob/PaperQAAgent/tree/v1.0.0)

---

## Highlights

- **Multi-Format Native Provenance (PDF, Word, Markdown, TXT)** — `PyMuPDF + PDF.js v6` preserves merged bounding boxes (`[p.2]`) for PDFs; a zero-dependency OOXML parser extracts headings, numbered paragraphs, and tables (`[¶5]`) for Word (`.docx`); and a line-accurate text indexer tracks exact line spans (`[L12-18]`) for Markdown and TXT files inside a dual-mode source viewer.
- **Offline-First Baseline, 18 Opt-In LLM Providers** — Validate ingestion, retrieval, SSE streaming and citation navigation offline without credentials. The settings panel saves your current model and endpoint automatically. On a trusted device, select **Remember API key in this browser** to store the key in plain text in localStorage and restore the model after restart.
- **Hybrid Retrieval & Strict Citation Verification** — Blends vector cosine similarity (`0.72`) with lexical overlap / trigram similarity (`0.28`) across `Mild · Fast`, `Crisp · Balanced`, and `Sharp · Deep` retrieval plans. With `Strict shield` enabled, answers lacking valid evidence references undergo a single-pass revision and automatically fall back to verbatim evidence excerpts if verification still fails.
- **4-Source Academic Search & Dual Storage** — Query **OpenAlex**, **Semantic Scholar**, **Crossref**, and **arXiv** concurrently with per-source fault isolation and one-click PDF import. Run ephemerally in memory or persist metadata, vectors, and chat sessions in **PostgreSQL + pgvector** with automated migrations.

---

## Workspace Walkthrough

| 1. Onboarding & Drag-Drop Upload | 2. Auto-Fit Reader & Starter Prompts |
| :---: | :---: |
| ![Initial workspace](docs/screenshots/01-workspace-en.png) | ![PDF reader and starter questions](docs/screenshots/02-reading-en.png) |
| Three-pane resizable studio (`中 / EN` toggle), multi-format upload, and multi-source academic search. | Offscreen double-buffered `PDF.js` canvas auto-fitted to width, session document switcher, and one-click starter questions. |

### From the answer to the source on a phone

At widths up to 1120 px, use the tabs to switch between the library, chat and source. An answer leaves the chat visible. Tap the inline `p.2` link or the evidence card to see the highlighted passage.

<p align="center">
  <img src="docs/screenshots/06-mobile-chat-en.png" width="280" alt="Answer with a citation to page 2" />
  <img src="docs/screenshots/07-mobile-reader-en.png" width="280" alt="Highlighted passage fitted to the phone viewport" />
</p>

Use **New chat** to start a separate conversation about the same document. If loading a conversation fails, follow-up questions stay with the previous one. The [model settings drawer](docs/screenshots/04-settings-en.png) lets you test a provider and restore the server default.

---

## Architecture & Grounded QA Pipeline

```mermaid
flowchart LR
  subgraph Ingestion["1. Single-Document Ingestion"]
    A["PDF upload / academic import"] --> B["PyMuPDF Page Parser + Union BBox"]
    T["DOCX / Markdown / TXT"] --> U["OOXML blocks or source lines"]
    U --> C
    B --> C["Hash (Offline) or Cloud Embeddings"]
    C --> D[("In-Memory or PostgreSQL + pgvector")]
  end

  subgraph GroundedQA["2. Grounded QA & Citation Verification"]
    E["User Question (Fast / Balanced / Deep)"] --> F["Hybrid Recall (0.72 Vector + 0.28 Lexical)"]
    D --> F
    F --> G["Evidence Packet (Chunk ID + Locator + Optional BBox)"]
    G --> H["SSE LLM Stream or Local Extractive Fallback"]
    H --> I{"CitationVerifier"}
    I -- "Pass" --> J["Final Answer + Interactive Citations"]
    I -- "Fail (Strict)" --> K["1x Model Revision -> Excerpt Fallback"]
    K --> J
  end

  J --> M["Word block or source line highlight"]
  J --> L["PDF.js Viewport Transform & BBox Highlight"]
```

> The original PDF workflow’s editable draw.io sources and 7 vector diagrams (system context, deployment, indexing, hybrid RAG, SSE sequence, citation verification, and ER schema) are available in **[docs/diagrams/README.md](docs/diagrams/README.md)**.

---

## Quick Start

### Windows (Recommended Tested Path)

Requires **Python 3.12**, **Node.js 24** (`>=22.13`), and **PowerShell** on Windows. Initial setup requires network access to create an isolated virtual environment (`apps/api/.venv`) and install `apps/web` dependencies while preserving any existing `.env`.

```powershell
.\scripts\setup.ps1
.\scripts\start.ps1
```

1. Open **[http://127.0.0.1:3000](http://127.0.0.1:3000)**.
2. Upload a file from the table in the library or use the upload button below the question box.
3. Once ready, ask the matching question. Click an inline link, an evidence card or an entry in **Cited Anchors** to check the highlighted source.

| Synthetic file | Question | What to check |
|---|---|---|
| [PDF](examples/papers/field-study.pdf) | What was the retrieval precision? | `p.2` shows 87 percent and a 74 percent lexical baseline |
| [Word](examples/papers/technical-brief.docx) | What was the DOCX recall and median parse time? | [Table ¶7](docs/screenshots/08-word-en.png), DOCX row, 91 percent and 42 ms |
| [Markdown](examples/papers/experiment-notes.md) | How far did unverified claims fall? | [Lines 7–10](docs/screenshots/09-markdown-en.png), 2.4 percent on line 10 |
| [Text](examples/papers/harvest-log.txt) | How many crates were in the orchard harvest? | `L1-3`, 310 crates on line 2 |

All fixture values are fictional. The retrieval evaluation below uses only the six-page PDF.

> **Using `.env` Cloud Providers & Persistence**: The default launcher sets `PAPERQA_OFFLINE=1` and ignores root `.env` secrets so demos stay local and reproducible. To load your local `.env` (`LLM_*`, `EMBEDDING_*`, `STORAGE_BACKEND=postgres`), run:
> ```powershell
> .\scripts\start.ps1 -Configured
> ```
> Note: Switching providers in the browser or running academic search sends queries/excerpts to external services and may incur provider charges.

### Manual / Cross-Platform Startup (macOS / Linux)

```bash
# Terminal 1 — FastAPI backend (offline demo mode)
python3.12 -m venv apps/api/.venv
source apps/api/.venv/bin/activate
python -m pip install -c apps/api/constraints.txt -e "./apps/api[dev]"
PAPERQA_OFFLINE=1 python -m uvicorn app.main:app --app-dir apps/api --host 127.0.0.1 --port 8000

# Terminal 2 — Next.js web workspace (from repository root)
npm ci --prefix apps/web
npm --prefix apps/web run dev -- --hostname 127.0.0.1 --port 3000
```

Interactive API documentation is served at **[http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)** and exported statically in **[docs/02-design/openapi.json](docs/02-design/openapi.json)**.

---

## Verification & Evaluation Summary

Stop any running service on ports `3000` / `8000` before running the automated verification suite:

```powershell
# 1. Full quality gate: Ruff + Pytest + Agent baseline check + ESLint + TypeScript + Next production build
.\scripts\test.ps1

# 2. Minimal standalone CLI prototype (PyMuPDF only)
apps\api\.venv\Scripts\python.exe examples/mvp/demo.py examples/papers/field-study.pdf "What was the retrieval precision?"

# 3. Reproducible 20-question retrieval & abstention ablation benchmark
apps\api\.venv\Scripts\python.exe evaluation/scripts/run.py

# 4. Evaluate 45 Agent scenarios and compare against the recorded baseline
apps\api\.venv\Scripts\python.exe evaluation/scripts/run_agent.py --baseline evaluation/results/agent-current/report.json --check
```

Open the [interactive Agent report](evaluation/results/agent-current/index.html) locally. New runs write the HTML and JSON files under `.tmp/agent-evaluation/`.

### Offline Retrieval Ablation Snapshot (`field-study.pdf`, 15 Answerable + 5 Unanswerable)

| Metric (`fast`, `strict_citations=true`) | Without Lexical Overlap Filter | With Lexical Overlap Filter | Trade-off Analysis |
| :--- | :---: | :---: | :--- |
| **Cited Cards Matching Gold Page** | `12 / 48` (25.00%) | **`12 / 17` (70.59%)** | Cards missing the gold page fell from 36 to 5 |
| **Answerable Questions Hitting Gold Page** | `12 / 15` | `12 / 15` | Only excerpts shown in the answer count as cited |
| **Unanswerable Questions Correctly Abstained** | `1 / 5` | **`3 / 5`** | Same-topic unanswerable queries still retrieve topical background chunks |
| **False Abstentions on Answerable Questions** | `1 / 15` | `3 / 15` | Documented precision vs. recall trade-off in [evaluation/README.md](evaluation/README.md) |

The [browser walkthrough](scripts/browser.cjs) refreshes both screenshot sets. The [interaction suite](scripts/browser-regression.cjs) checks 22 language and viewport combinations, delayed responses, failed session switches, page bounds and key masking. Both run separately against the local production build. See [acceptance instructions](docs/06-delivery/部署与验收.md) for setup and [database checks](scripts/pg-validation/run.mjs) for migration coverage.

---

## Documentation Map

| Area | Entry Points |
| :--- | :--- |
| **User Guide & Demo Questions** | [Chinese User Manual](docs/USAGE.zh-CN.md) · [Sample Questions](examples/questions/README.md) · [Standalone CLI MVP](examples/mvp/README.md) |
| **Requirements & Traceability** | [Project Background](docs/01-requirements/01-项目立项与背景.md) · [PRD](docs/01-requirements/02-产品需求文档-PRD.md) · [Traceability Matrix](docs/01-requirements/04-需求追踪矩阵.md) |
| **Architecture & API Design** | [Tech Decisions](docs/02-design/技术选型与决策.md) · [System & DB Design](docs/02-design/系统与数据库设计.md) · [API Reference](docs/02-design/API.md) · [SVG Diagram Atlas](docs/diagrams/README.md) |
| **Testing, Delivery & Report** | [Test Report](docs/05-testing/测试报告.md) · [Deployment & Acceptance](docs/06-delivery/部署与验收.md) · [Final Engineering Report (PDF)](docs/07-report/项目研发与交付报告.pdf) |

---

## Scope & Security Boundaries

- **Trusted Local Use Only**: The API and static PDF mount have **no user authentication or multi-tenant isolation**. Bind services exclusively to loopback (`127.0.0.1`) on a trusted machine.
- **Provenance vs. Semantic Entailment**: Citation verification confirms that cited pages, block spans, line ranges or chunk IDs belong to the retrieved evidence packet; it cannot guarantee numerical or semantic faithfulness (for example, a wrong number citing the right page can still pass page checks). Always inspect the highlighted passage before relying on a generated claim.
- **Current Release Boundaries**: Scanned/image-only PDFs require external OCR prior to upload (`422` diagnostic returned). Word tables use a structured view. OCR and production concurrency are outside the scope of this build.
- **Database Upgrades**: `PostgreSQL + pgvector` is optional. Back up your database and source files before upgrading; legacy vector dimension migrations clear old embeddings and require reindexing. Migration 003 adds format, MIME type and locator columns without clearing vectors. Migration 004 adds research projects, membership and ordered chat scopes. Migration 005 adds long-term memories and their sources. Migration 006 persists Agent checkpoints. Refreshing the page reconnects to a running task. PostgreSQL restores unfinished work across API restarts. Paused tasks wait for Resume.
