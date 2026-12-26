# PaperQAAgent

[简体中文](README.zh-CN.md) · [Delivery index](docs/README.md) · [Release history](CHANGELOG.md)

PaperQAAgent 1.0 is a local, single-paper reading workspace. Upload a text PDF, ask a question, and click a cited excerpt to inspect the source page. The default demo uses deterministic token hashing and extractive answers. Cloud embedding and generation are opt-in.

![Citation navigation in the local demo](docs/screenshots/03-citation.png)

## Run locally

Use Python 3.12, Node 24 and PowerShell on Windows. Setup needs network access. It creates an isolated API environment, preserves an existing .env and runs npm ci in apps/web.

```powershell
.\scripts\setup.ps1
.\scripts\start.ps1
```

Open [the workspace](http://127.0.0.1:3000). Upload [the six-page fixture](examples/papers/field-study.pdf) and ask *What was the retrieval precision?* Confirm **87 percent** on page 2. These numbers are fictional. Keep the service on a trusted machine. It has no authentication.

The default launcher ignores server secrets in .env. Switching providers in the browser or searching external sources can still trigger network requests. Use `.\scripts\start.ps1 -Configured` to load your local .env. Setting EMBEDDING_PROVIDER=qwen requires EMBEDDING_API_KEY. A remote indexer receives text from the document. The answer provider receives retrieved evidence, the question and potentially prior conversation context. Provider usage may incur charges.

## Other environments

```bash
python3.12 -m venv apps/api/.venv
source apps/api/.venv/bin/activate
python -m pip install -c apps/api/constraints.txt -e "./apps/api[dev]"
PAPERQA_OFFLINE=1 python -m uvicorn app.main:app --app-dir apps/api --host 127.0.0.1 --port 8000
# Second terminal, from the repository root
npm ci --prefix apps/web
npm --prefix apps/web run dev -- --hostname 127.0.0.1 --port 3000
```

Windows is the tested path. API documentation is available at [localhost](http://127.0.0.1:8000/docs) and in [OpenAPI JSON](docs/02-design/openapi.json).

## Verification

- Stop the running service before `.\scripts\test.ps1`. The script checks Python, TypeScript, ESLint and the production build.
- [Standalone CLI](examples/mvp/README.md) runs with PyMuPDF alone. [Evaluation](evaluation/README.md) includes per-question evidence ranks and negative cases.
- PostgreSQL with pgvector is optional. Before upgrading, back up the database and PDFs. Legacy vector migrations clear old embeddings and require reindexing. See [deployment](docs/06-delivery/部署与验收.md).
- Citation checks validate document references. Read the cited text before using a generated claim. OCR, multi-paper reasoning and multi-tenant access control are outside this release.
