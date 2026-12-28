# PaperQAAgent

<p>
  <img src="https://img.shields.io/badge/Workspace-main-216865" alt="Workspace on main" />
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" alt="Python 3.12" />
  <img src="https://img.shields.io/badge/FastAPI-PyMuPDF-009688?logo=fastapi&logoColor=white" alt="FastAPI & PyMuPDF" />
  <img src="https://img.shields.io/badge/Next.js_16-React_19-000000?logo=next.js&logoColor=white" alt="Next.js 16 & React 19" />
  <img src="https://img.shields.io/badge/PDF.js-v6_Canvas-B84A2E" alt="PDF.js v6" />
  <img src="https://img.shields.io/badge/Offline_Demo-Zero_API_Key-15734B" alt="Offline Ready" />
  <img src="https://img.shields.io/badge/Tests-68_Pytest_%2B_Playwright-2E3D3C" alt="68 Tests & Playwright" />
</p>

**[简体中文](README.zh-CN.md)** · **[Delivery Index](docs/README.md)** · **[Architecture Diagrams](docs/diagrams/README.md)** · **[Evaluation](evaluation/README.md)** · **[Changelog](CHANGELOG.md)**

**PaperQAAgent 1.0** is a local, single-paper reading and citation-grounded QA workspace. Upload a text-selectable PDF (or import one from academic search), ask a question, and click any cited excerpt or inline `[p.X]` tag to jump straight back to the source PDF page with bounding-box highlighting.

The local PDF workflow needs **no API key**. It uses token hashing and extracts passages from the paper. External search, remote models and PostgreSQL persistence are optional.

![The answer cites page 2, where the PDF shows 87 percent and a 74 percent baseline](docs/screenshots/03-citation-en.png)

These screenshots show the [December 28 workspace update](CHANGELOG.md) on `main`. The [v1.0.0 snapshot](https://github.com/Dithob/PaperQAAgent/tree/v1.0.0) predates this update. The language switch changes the interface. Source excerpts and server responses retain their original language.

---

## Highlights

- **Coordinate-Grounded PDF Traceability** — `PyMuPDF` parses papers page by page, preserving character spans and merged block bounding boxes (`bbox`). Clicking an evidence card or an inline `p.2` pill turns `PDF.js` to the exact page and highlights the cited passage. Locally uploaded PDFs render directly from the browser's `File` buffer with zero redundant HTTP downloads.
- **Offline-First Baseline, 18 Opt-In LLM Providers** — Validate the entire ingestion, retrieval, SSE streaming, and citation-navigation loop offline without credentials. When needed, connect any of 18 built-in provider templates from the slide-over drawer; browser API keys stay in session memory by default and are never persisted to `localStorage`.
- **Hybrid Retrieval & Strict Citation Verification** — Blends vector cosine similarity (`0.72`) with lexical overlap / trigram similarity (`0.28`) across `Fast`, `Balanced`, and `Deep` retrieval plans. With `Strict citations` enabled, answers lacking valid evidence references undergo a single-pass revision and automatically fall back to verbatim evidence excerpts if verification still fails.
- **4-Source Academic Search & Dual Storage** — Query **OpenAlex**, **Semantic Scholar**, **Crossref**, and **arXiv** concurrently with per-source fault isolation and one-click PDF import. Run ephemerally in memory or persist metadata, vectors, and chat sessions in **PostgreSQL + pgvector** with automated migrations.

---

## Workspace Walkthrough

| 1. Onboarding & Drag-Drop Upload | 2. Auto-Fit Reader & Starter Prompts |
| :---: | :---: |
| ![Initial workspace](docs/screenshots/01-workspace-en.png) | ![PDF reader and starter questions](docs/screenshots/02-reading-en.png) |
| Three-pane resizable studio (`中 / EN` toggle), drag-and-drop PDF upload, and multi-source academic search. | Offscreen double-buffered `PDF.js` canvas auto-fitted to width, session paper switcher, and one-click starter questions. |

### From the answer to the source on a phone

At widths up to 1120 px, use the tabs to switch between the library, chat and PDF. An answer leaves the chat visible. Tap the inline `p.2` link or the evidence card to see the highlighted passage.

<p align="center">
  <img src="docs/screenshots/06-mobile-chat-en.png" width="280" alt="Answer with a citation to page 2" />
  <img src="docs/screenshots/07-mobile-reader-en.png" width="280" alt="Highlighted passage fitted to the phone viewport" />
</p>

Use **New chat** to start a separate conversation about the same paper. If loading a conversation fails, follow-up questions stay with the previous one. The [model settings drawer](docs/screenshots/04-settings-en.png) lets you test a provider and restore the server default.

---

## Architecture & Grounded QA Pipeline

```mermaid
flowchart LR
  subgraph Ingestion["1. Single-Paper Ingestion"]
    A["Local PDF Upload / 4-Source Import"] --> B["PyMuPDF Page Parser + Union BBox"]
    B --> C["Hash (Offline) or Cloud Embeddings"]
    C --> D[("In-Memory or PostgreSQL + pgvector")]
  end

  subgraph GroundedQA["2. Grounded QA & Citation Verification"]
    E["User Question (Fast / Balanced / Deep)"] --> F["Hybrid Recall (0.72 Vector + 0.28 Lexical)"]
    D --> F
    F --> G["Evidence Packet (Chunk ID + Page + BBox)"]
    G --> H["SSE LLM Stream or Local Extractive Fallback"]
    H --> I{"CitationVerifier"}
    I -- "Pass" --> J["Final Answer + Interactive Citations"]
    I -- "Fail (Strict)" --> K["1x Model Revision -> Excerpt Fallback"]
    K --> J
  end

  J --> L["PDF.js Viewport Transform & BBox Highlight"]
```

> Full editable draw.io sources and 7 vector diagrams (system context, deployment, indexing, hybrid RAG, SSE sequence, citation verification, and ER schema) are available in **[docs/diagrams/README.md](docs/diagrams/README.md)**.

---

## Quick Start

### Windows (Recommended Tested Path)

Requires **Python 3.12**, **Node.js 24** (`>=22.13`), and **PowerShell** on Windows. Initial setup requires network access to create an isolated virtual environment (`apps/api/.venv`) and install `apps/web` dependencies while preserving any existing `.env`.

```powershell
.\scripts\setup.ps1
.\scripts\start.ps1
```

1. Open **[http://127.0.0.1:3000](http://127.0.0.1:3000)**.
2. Upload the built-in six-page synthetic fixture **[examples/papers/field-study.pdf](examples/papers/field-study.pdf)**.
3. Click the starter question **`What was the retrieval precision?`** (or type it and press `Enter`).
4. Click the **`Page 2`** evidence card (or inline **`p.2`** badge) to inspect **`87 percent`** alongside the **`74 percent`** lexical baseline on page 2. *(All numbers in `field-study.pdf` are fictional test data.)*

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
# 1. Full quality gate: Ruff + 68 Pytest cases + ESLint + TypeScript + Next production build
.\scripts\test.ps1

# 2. Minimal standalone CLI prototype (PyMuPDF only)
apps\api\.venv\Scripts\python.exe examples/mvp/demo.py examples/papers/field-study.pdf "What was the retrieval precision?"

# 3. Reproducible 20-question retrieval & abstention ablation benchmark
apps\api\.venv\Scripts\python.exe evaluation/scripts/run.py
```

### Offline Retrieval Ablation Snapshot (`field-study.pdf`, 15 Answerable + 5 Unanswerable)

| Metric (`fast`, `strict_citations=true`) | Without Lexical Overlap Filter | With Lexical Overlap Filter | Trade-off Analysis |
| :--- | :---: | :---: | :--- |
| **Cited Cards Matching Gold Page** | `14 / 57` (24.56%) | **`12 / 18` (66.67%)** | Cards missing the gold page fell from 43 to 6 |
| **Answerable Questions Hitting Gold Page** | `14 / 15` | `12 / 15` | Paraphrased queries without shared content tokens require semantic embeddings |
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
- **Provenance vs. Semantic Entailment**: Citation verification confirms that cited pages/chunk IDs belong to the retrieved evidence packet; it cannot guarantee numerical or semantic faithfulness (for example, a wrong number citing the right page can still pass page checks). Always inspect the highlighted PDF passage before relying on a generated claim.
- **Current Release Boundaries**: Scanned/image-only PDFs require external OCR prior to upload (`422` diagnostic returned). Multi-paper synthesis, table/figure vision parsing, and production concurrency are outside the scope of `1.0`.
- **Database Upgrades**: `PostgreSQL + pgvector` is optional. Back up your database and PDF directory before upgrading; legacy vector dimension migrations clear old embeddings and require `qaagent-reindex`.
