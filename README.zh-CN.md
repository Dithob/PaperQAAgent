# <img src="docs/brand/purper-mark.svg" width="34" align="absmiddle" alt="Purper" /> Purper 2.0

> **Purple Pepper for Documents · 紫辣文档阅读器，问答证据定位归因**

<p>
  <img src="https://img.shields.io/badge/Purper-v2.0_多格式溯源-5E2D91" alt="Purper 2.0" />
  <img src="https://img.shields.io/badge/Formats-PDF_%7C_DOCX_%7C_MD_%7C_TXT-C83E5B" alt="Multi-Format Support" />
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" alt="Python 3.12" />
  <img src="https://img.shields.io/badge/FastAPI-PyMuPDF_%2B_OOXML-009688?logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Next.js_16-React_19-000000?logo=next.js&logoColor=white" alt="Next.js 16 & React 19" />
  <img src="https://img.shields.io/badge/离线演示-零密钥可复现-1F8268" alt="Offline Ready" />
  <img src="https://img.shields.io/badge/自动化验证-Pytest_%2B_Playwright-2E283E" alt="Pytest & Playwright" />
</p>

**[English](README.md)** · **[全流程交付导航](docs/README.md)** · **[架构设计图册](docs/diagrams/README.md)** · **[检索评测报告](evaluation/README.md)** · **[1.0 交付报告 (PDF)](docs/07-report/项目研发与交付报告.pdf)** · **[更新记录](CHANGELOG.md)**

**Purper 2.0** 是一个支持中英文界面的本地文档问答工作台。上传一份 PDF、Word、Markdown 或 TXT，提问后点击回答中的引用，就能回到对应的页面、段落、表格或源码行，核对数字和上下文。可直接向单篇文档提问，也可[创建研究项目](docs/USAGE.zh-CN.md#61-在项目中对比论文)，按勾选顺序对比多篇文档、连续追问和回查原文。通过输入框下方的[记忆](docs/USAGE.zh-CN.md#62-管理长期记忆)管理跨会话研究方向、技术偏好和历史研究记录。项目与单篇记忆独立，个人记忆跨项目使用。提交研究任务后，可[查看实时计划](docs/USAGE.zh-CN.md#63-查看研究计划与工具执行进度)，跟踪分篇检索、证据补查、指标对比和引用校验。

默认使用本地词项哈希检索和原文摘录，**无需 API Key**。可按需配置生成模型、语义向量服务及 PostgreSQL 持久化。

![Purper 工作台 — 从问答结论与证据卡片一键回到 PDF 第 2 页核对原文](docs/screenshots/03-citation.png)

截图取自本地 Purper 2.0 工作台。顶栏可切换明暗主题和中英文界面，原文与历史回答保留原语言。[项目介绍与面试手册](docs/08-project-intro/项目介绍与面试手册.md)包含四种文件的演示步骤和工程取舍。[首版源码](https://github.com/Dithob/PaperQAAgent/tree/v1.0.0)保留旧界面。

---

## 核心特性

- **多格式原生锚点溯源（PDF / Word / MD / TXT）** — PDF 基于 `PyMuPDF + PDF.js v6` 实现跨缩放包围框（`bbox`）定位（`[p.2]`）；Word (`.docx`) 原生解析 OOXML 章节、段落与二维表格并锚定段落块号（`[¶5]`）；Markdown 与 TXT 精确追踪源码行号区间（`[L12-18]`），右侧双模阅读器按格式自动切换画布或结构化高亮视图。
- **零密钥离线基线 + 18 种模型配置模板** — 离线时可使用词项哈希检索和原文摘录。设置面板提供 OpenAI、Anthropic、Gemini、DeepSeek、通义千问、智谱、Moonshot、SiliconFlow、OpenRouter、Ollama 等 18 套模板，自动保存当前模型和接口地址。在个人设备上勾选**在此浏览器记住 API Key** 后，密钥会明文保存在 `localStorage` 中，重启后自动恢复。
- **混合检索与严格引用校验** — 融合向量余弦相似度（`0.72`）与词法重合度 / 三元组相似度（`0.28`），提供 `速览 · Mild`、`均衡 · Crisp`、`深挖 · Sharp` 三档检索策略。开启**严格溯源**后，若模型输出缺少有效证据引用或引用越界，系统会自动发起一次修订请求；仍未通过则安全回退为可核验的原文证据摘要。
- **四源学术检索与双存储架构** — 支持并发检索 **OpenAlex**、**Semantic Scholar**、**Crossref** 与 **arXiv**，具备单源超时/限流故障隔离与公开 PDF 一键导入入库能力；支持零依赖内存模式与 `PostgreSQL + pgvector + pg_trgm` 持久化模式（含新旧库自动迁移）。

---

## 工作台界面一览

| 1. 引导式空状态与拖拽上传 | 2. 自动适宽阅读器与推荐提问 |
| :---: | :---: |
| ![初始工作台](docs/screenshots/01-workspace.png) | ![阅读与推荐提问](docs/screenshots/02-reading.png) |
| 三栏可拖拽/可折叠布局（支持顶栏 `中 / EN` 实时切换）、四种格式的本地上传与多源学术检索面板。 | 离屏双缓冲 `PDF.js` 画布自动适宽渲染、会话文档夹快速回切，以及面向学术精读的一键推荐问题卡片。 |

### 在手机上从回答回到原文

窗口宽度不超过 1120 像素时，用顶部标签切换文档库、原位问答和原文核查。回答完成后保留问答页。点击文内的 `p.2` 或证据卡片，再到第 2 页核对原文。

<p align="center">
  <img src="docs/screenshots/06-mobile-chat.png" width="280" alt="问答页展示第 2 页证据卡片" />
  <img src="docs/screenshots/07-mobile-reader.png" width="280" alt="点击引用后，PDF 自动适宽并高亮证据" />
</p>

点击**新对话**可以围绕同一份文档另开会话。切换失败时，追问仍发送到原会话。在[模型设置面板](docs/screenshots/04-settings.png)中可以测试当前配置，也可以恢复使用服务端默认模型或本地摘录。

---

## 系统架构与引用校验链路

新版由 [DocumentService](apps/api/app/services/document_service.py) 分派解析方式，检索与问答共用携带 `locator` 的证据包。[系统与数据库设计](docs/02-design/系统与数据库设计.md)说明三种定位方式和迁移步骤。下图展示 PDF 路径。

![01 系统职责与调用方向](docs/diagrams/01-system.svg)

![06 引用校验与页面定位](docs/diagrams/06-citation.svg)

> 首版 PDF 流程包含 **7 张可编辑矢量图**（系统职责、单机部署、PDF 入库索引、混合检索、SSE 问答时序、引用校验定位、数据库实体关系），均附带 `.drawio` 源文件，详见 **[设计图册](docs/diagrams/README.md)**。

---

## 三分钟快速上手

### Windows 一键启动（推荐已验证路径）

建议使用 **Python 3.12**、**Node.js 24**（`>=22.13`）与 **Windows PowerShell 7**。首次安装依赖需联网，脚本会创建隔离的后端虚拟环境（`apps/api/.venv`）、保留已有 `.env` 并按锁文件安装前端依赖：

```powershell
.\scripts\setup.ps1
.\scripts\start.ps1
```

1. 浏览器打开 **[http://127.0.0.1:3000](http://127.0.0.1:3000)**。
2. 在左栏选择或拖入下表中的一份文件，确认上传。也可用提问框下方的上传按钮直接解析。
3. 文档就绪后，输入同一行的问题并按 `Enter`。点击回答里的引用、证据卡片或左栏「卷内命中锚点」，核对右侧高亮。

| 合成样例 | 建议问题 | 预期定位与核对内容 |
|---|---|---|
| [PDF 论文](examples/papers/field-study.pdf) | What was the retrieval precision? | `p.2` 的实验结果为 87 percent，词法基线为 74 percent |
| [Word 简报](examples/papers/technical-brief.docx) | What was the DOCX recall and median parse time? | [第 7 个结构块](docs/screenshots/08-word.png)是表格，DOCX 行为 91 percent、42 ms |
| [Markdown 笔记](examples/papers/experiment-notes.md) | How far did unverified claims fall? | [第 7–10 行](docs/screenshots/09-markdown.png)中，第 10 行写着 2.4 percent |
| [TXT 日志](examples/papers/harvest-log.txt) | How many crates were in the orchard harvest? | `L1-3` 中，第 2 行写着 310 crates |

样例数字均为虚构数据。20 题检索消融只使用六页 PDF，Agent 评测另外使用三篇合成材料。

> **启用 `.env` 远程模型或持久化数据库**：默认 `start.ps1` 强制启用离线可复现配置（忽略根目录 `.env` 密钥，使用内存与 `.tmp/demo-pdfs`）。如需加载本地 `.env` 中的向量模型、生成模型或 PostgreSQL 配置，请停止服务后执行：
> ```powershell
> .\scripts\start.ps1 -Configured
> ```
> 提示：在前端切换远程服务商或发起多源学术检索会向对应外部服务发送请求文本，使用前请确认论文数据权限与服务商计费说明。

### 跨平台手动启动（macOS / Linux）

```bash
# 终端 1 — 启动 FastAPI 后端（离线演示模式）
python3.12 -m venv apps/api/.venv
source apps/api/.venv/bin/activate
python -m pip install -c apps/api/constraints.txt -e "./apps/api[dev]"
PAPERQA_OFFLINE=1 python -m uvicorn app.main:app --app-dir apps/api --host 127.0.0.1 --port 8000

# 终端 2 — 启动 Next.js 前端工作台（在仓库根目录执行）
npm ci --prefix apps/web
npm --prefix apps/web run dev -- --hostname 127.0.0.1 --port 3000
```

后端交互式接口文档位于 **[http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)**，静态导出规范见 **[openapi.json](docs/02-design/openapi.json)**。

---

## 工程验证与检索评测

运行回归检查前请先停止占用 `3000` / `8000` 端口的服务：

```powershell
# 1. 全量质量门禁：Ruff + Pytest + Agent 基线比较 + ESLint + TypeScript + Next 生产构建
.\scripts\test.ps1

# 2. 仅依赖 PyMuPDF 的最小命令行原型（MVP）
apps\api\.venv\Scripts\python.exe examples/mvp/demo.py examples/papers/field-study.pdf "What was the retrieval precision?"

# 3. 20 题离线检索与拒答消融评测（自动复算过滤前后两组结果）
apps\api\.venv\Scripts\python.exe evaluation/scripts/run.py

# 4. 45 个 Agent 场景，比较基线并生成交互报告
apps\api\.venv\Scripts\python.exe evaluation/scripts/run_agent.py --baseline evaluation/results/agent-current/report.json --check
```

[Agent 评测报告](evaluation/results/agent-current/index.html)支持按题号、工具和失败维度查看明细。新一轮结果写入 `.tmp/agent-evaluation/`，详见[指标与复跑说明](evaluation/README.md)。

### 离线检索过滤消融摘要

| 完整问答评测指标（`fast` 档 + 严格引用校验） | 关闭有效词过滤 | 开启有效词过滤 | 工程取舍分析 |
| :--- | :---: | :---: | :--- |
| **返回卡片指向标注金标页的比例** | `12 / 48`（25.00%） | **`12 / 17`（70.59%）** | 未命中金标页的卡片从 36 张降至 5 张 |
| **至少返回一张正确页的有答案题数** | `12 / 15` | `12 / 15` | 按正文实际引用的片段统计，关闭过滤也不保证前四个摘录中有正确页 |
| **无答案题正确拒答数** | `1 / 5` | **`3 / 5`** | 同主题但缺失所问事实的问题仍可能召回背景段落 |
| **有答案题误拒数** | `1 / 15` | `3 / 15` | 准确率与召回率权衡及逐题复盘见 [评测说明](evaluation/README.md) |

[主流程脚本](scripts/browser.cjs)验证上传、流式问答、重复定位和侧栏拖动，并刷新中英文截图。[交互回归脚本](scripts/browser-regression.cjs)检查 22 组语言与窗口宽度、会话切换失败、请求乱序、页码边界和密钥遮罩。两者需要另行启动本地生产构建，详见[验收步骤](docs/06-delivery/部署与验收.md)。另附[嵌入式数据库迁移测试](scripts/pg-validation/run.mjs)。

---

## 全流程文档导航

| 目标场景 | 推荐入口 |
| :--- | :--- |
| **了解详细配置、模型接入与日常用法** | [中文使用手册](docs/USAGE.zh-CN.md) · [三分钟演示问题清单](examples/questions/README.md) |
| **只跑最精简的纯 Python 命令行原型** | [独立 MVP 说明与代码](examples/mvp/README.md) · [运行截图](docs/screenshots/05-mvp.png) |
| **复查需求边界、系统架构与数据库设计** | [产品需求文档 PRD](docs/01-requirements/02-产品需求文档-PRD.md) · [技术选型](docs/02-design/技术选型与决策.md) · [系统与数据库设计](docs/02-design/系统与数据库设计.md) · [API 说明](docs/02-design/API.md) |
| **核查测试证据、逐题评测数据与演进复盘** | [测试与评测报告](docs/05-testing/测试报告.md) · [评测数据集与口径](evaluation/README.md) · [演进与问题复盘](docs/04-iterations/演进与问题复盘.md) |
| **部署持久化环境或准备项目讲解** | [部署与验收指南](docs/06-delivery/部署与验收.md) · [首版研发与交付报告](docs/07-report/项目研发与交付报告.md) · [演示与文档导航](docs/README.md) |

---

## 适用边界与安全提示

- **仅限受信任本机运行**：当前版本的 API 与静态 PDF 目录未设用户登录与多租户鉴权，请仅绑定本机回环地址（`127.0.0.1`）在可信个人环境使用。
- **引用存在性校验 ≠ 语义蕴含保证**：引用校验器负责确认回答所引页码、结构块、行号或片段 ID 属于本次召回的证据集合，但无法单靠页码发现“引对页码却写错数值”的情形，也不是语义忠实度评分；使用任何生成结论前请点击卡片核对右侧原文，尤其留意改写提问、表格与双栏排版。
- **当前版本能力边界**：每轮可选 1–12 篇项目文档，Word 采用结构视图，不还原分页和样式；暂不包含扫描件 OCR（上传纯图片 PDF 会明确返回 `422` 提示）、自动生成完整文献综述与高并发多租户支持。
- **数据库升级备份**：PostgreSQL 与 pgvector 为可选项；升级或切换向量维度前请一并备份数据库与原文件目录，001、002 会清空旧向量，需重建索引。003 补充格式、媒体类型和定位字段。004 新增项目、文档成员关系和会话范围快照。005 新增长期记忆和来源。006 增加 Agent 检查点。页面刷新后可以重新订阅进度，跨服务重启自动恢复需要 PostgreSQL。详见[暂停与继续](docs/USAGE.zh-CN.md#64-暂停继续与刷新页面)。
