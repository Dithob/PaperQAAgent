# PaperQAAgent 1.0

<p>
  <img src="https://img.shields.io/badge/工作台-main-216865" alt="main 分支工作台" />
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" alt="Python 3.12" />
  <img src="https://img.shields.io/badge/FastAPI-PyMuPDF-009688?logo=fastapi&logoColor=white" alt="FastAPI & PyMuPDF" />
  <img src="https://img.shields.io/badge/Next.js_16-React_19-000000?logo=next.js&logoColor=white" alt="Next.js 16 & React 19" />
  <img src="https://img.shields.io/badge/PDF.js-v6_高清画布-B84A2E" alt="PDF.js v6" />
  <img src="https://img.shields.io/badge/离线演示-零密钥可复现-15734B" alt="Offline Ready" />
  <img src="https://img.shields.io/badge/自动化验证-68_Pytest_%2B_Playwright-2E3D3C" alt="68 Tests & Playwright" />
</p>

**[English](README.md)** · **[全流程交付导航](docs/README.md)** · **[架构设计图册](docs/diagrams/README.md)** · **[检索评测报告](evaluation/README.md)** · **[最终交付报告 (PDF)](docs/07-report/项目研发与交付报告.pdf)** · **[更新记录](CHANGELOG.md)**

**PaperQAAgent 1.0** 是一个面向**单篇论文精读与原文坐标溯源**的本地阅读工作台。上传一篇文本型 PDF（或从学术检索源一键导入），围绕论文提问，点击回答中的**证据卡片**或文内 **`p.X` 页码胶囊**，右侧阅读器即可自动翻到对应页并用包围框高亮原文段落，方便核对数值与实验条件。

默认模式**无需配置任何 API Key**，即可通过本地确定性词项哈希（`hash`）与证据摘录跑通完整闭环；按需接入云端或本地 Ollama 等 **18 家模型服务商**与 `PostgreSQL + pgvector` 持久化存储后，可获得语义向量召回与流式综合回答。

![PaperQAAgent 工作台 — 从问答结论与证据卡片一键回到 PDF 第 2 页核对原文](docs/screenshots/03-citation.png)

截图来自 `main` 分支的 [12 月 28 日工作台更新](CHANGELOG.md)。[v1.0.0 源码](https://github.com/Dithob/PaperQAAgent/tree/v1.0.0) 保留首版界面。切换中英文会更新界面文字，论文原文和已有回答保留原语言。

---

## 核心特性

- **坐标级 PDF 原文溯源** — 后端基于 `PyMuPDF` 按页切分文本并计算联合包围框（`bbox`），前端通过 `PDF.js v6` 视口坐标变换实现跨缩放比例的精确高亮与平滑滚动定位。本地上传的 PDF 直接复用浏览器内存中的 `File` 对象渲染，零二次网络下载、翻页无白屏闪烁。
- **零密钥离线基线 + 18 家模型即插即用** — 开箱内置离线词项哈希与原文摘录回退，确保无外网或无密钥环境下依然可验证、可复现；右侧配置抽屉内置 OpenAI、Anthropic、Gemini、DeepSeek、通义千问、智谱、Moonshot、SiliconFlow、OpenRouter、Ollama 等 18 套模板，API Key 默认仅驻留当前浏览器会话内存，不落盘 `localStorage`。
- **混合检索与严格引用校验** — 融合向量余弦相似度（`0.72`）与词法重合度 / 三元组相似度（`0.28`），提供 `快速 Fast`、`均衡 Balanced`、`深度 Deep` 三档检索策略。开启**严格引用校验**后，若模型输出缺少有效证据页码或引用越界，系统会自动发起一次修订请求；仍未通过则安全回退为可核验的原文证据摘要。
- **四源学术检索与双存储架构** — 支持并发检索 **OpenAlex**、**Semantic Scholar**、**Crossref** 与 **arXiv**，具备单源超时/限流故障隔离与公开 PDF 一键导入入库能力；支持零依赖内存模式与 `PostgreSQL + pgvector + pg_trgm` 持久化模式（含新旧库自动迁移）。

---

## 工作台界面一览

| 1. 引导式空状态与拖拽上传 | 2. 自动适宽阅读器与推荐提问 |
| :---: | :---: |
| ![初始工作台](docs/screenshots/01-workspace.png) | ![阅读与推荐提问](docs/screenshots/02-reading.png) |
| 三栏可拖拽/可折叠布局（支持顶栏 `中 / EN` 实时切换）、拖拽式本地 PDF 上传与多源学术检索面板。 | 离屏双缓冲 `PDF.js` 画布自动适宽渲染、会话论文夹快速回切，以及面向学术精读的一键推荐问题卡片。 |

### 在手机上从回答回到原文

窗口宽度不超过 1120 像素时，用顶部标签切换文献库、论文问答和 PDF 原文。回答完成后保留问答页。点击文内的 `p.2` 或证据卡片，再到第 2 页核对原文。

<p align="center">
  <img src="docs/screenshots/06-mobile-chat.png" width="280" alt="问答页展示第 2 页证据卡片" />
  <img src="docs/screenshots/07-mobile-reader.png" width="280" alt="点击引用后，PDF 自动适宽并高亮证据" />
</p>

点击**新对话**可以围绕同一篇论文另开会话。切换失败时，追问仍发送到原会话。在[模型设置面板](docs/screenshots/04-settings.png)中可以测试当前配置，也可以恢复使用服务端默认模型或本地摘录。

---

## 系统架构与引用校验链路

![01 系统职责与调用方向](docs/diagrams/01-system.svg)

![06 引用校验与页面定位](docs/diagrams/06-citation.svg)

> 仓库内置 **7 张可编辑矢量图**（系统职责、单机部署、PDF 入库索引、混合检索、SSE 问答时序、引用校验定位、数据库实体关系），均附带 `.drawio` 源文件，详见 **[设计图册](docs/diagrams/README.md)**。

---

## 三分钟快速上手

### Windows 一键启动（推荐已验证路径）

建议使用 **Python 3.12**、**Node.js 24**（`>=22.13`）与 **Windows PowerShell 7**。首次安装依赖需联网，脚本会创建隔离的后端虚拟环境（`apps/api/.venv`）、保留已有 `.env` 并按锁文件安装前端依赖：

```powershell
.\scripts\setup.ps1
.\scripts\start.ps1
```

1. 浏览器打开 **[http://127.0.0.1:3000](http://127.0.0.1:3000)**。
2. 拖拽或选择上传仓库内置的六页合成样本 **[examples/papers/field-study.pdf](examples/papers/field-study.pdf)**。
3. 待状态变为 **已就绪** 后，直接点击推荐卡片 **`What was the retrieval precision?`**（或手动输入后按 `Enter` 发送）。
4. 点击回答下方的 **`Page 2`** 证据卡片或正文中的 **`p.2`** 胶囊，在右侧第 2 页高亮框中同时核对实验结果 **`87 percent`** 与词法基线 **`74 percent`** 的对应条件。*（注：样本中的所有观测数值均为测试编写的虚构数据。）*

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
# 1. 全量质量门禁：Ruff + 68 项 Pytest 后端测试 + ESLint + TypeScript + Next 生产构建
.\scripts\test.ps1

# 2. 仅依赖 PyMuPDF 的最小命令行原型（MVP）
apps\api\.venv\Scripts\python.exe examples/mvp/demo.py examples/papers/field-study.pdf "What was the retrieval precision?"

# 3. 20 题离线检索与拒答消融评测（自动复算过滤前后两组结果）
apps\api\.venv\Scripts\python.exe evaluation/scripts/run.py
```

### 离线检索过滤消融摘要（6 页合成样本：15 道有答案题 + 5 道无答案题）

| 完整问答评测指标（`fast` 档 + 严格引用校验） | 关闭有效词过滤 | 开启有效词过滤 | 工程取舍分析 |
| :--- | :---: | :---: | :--- |
| **返回卡片指向标注金标页的比例** | `14 / 57`（24.56%） | **`12 / 18`（66.67%）** | 未命中金标页的卡片从 43 张降至 6 张 |
| **至少返回一张正确页的有答案题数** | `14 / 15` | `12 / 15` | 无共享实词的同义改写题在离线 hash 下存在召回上限 |
| **无答案题正确拒答数** | `1 / 5` | **`3 / 5`** | 同主题但缺失所问事实的问题仍可能召回背景段落 |
| **有答案题误拒数** | `1 / 15` | `3 / 15` | 准确率与召回率权衡及逐题复盘见 [评测说明](evaluation/README.md) |

[主流程脚本](scripts/browser.cjs)验证上传、流式问答、重复定位和侧栏拖动，并刷新中英文截图。[交互回归脚本](scripts/browser-regression.cjs)检查 22 组语言与窗口宽度、会话切换失败、请求乱序、页码边界和密钥遮罩。两者需要另行启动本地生产构建，详见[验收步骤](docs/06-delivery/部署与验收.md)。另附[嵌入式数据库迁移测试](scripts/pg-validation/run.mjs)。

---

## 我想做什么（全流程文档导航）

| 目标场景 | 推荐入口 |
| :--- | :--- |
| **了解详细配置、模型接入与日常用法** | [中文使用手册](docs/USAGE.zh-CN.md) · [三分钟演示问题清单](examples/questions/README.md) |
| **只跑最精简的纯 Python 命令行原型** | [独立 MVP 说明与代码](examples/mvp/README.md) · [运行截图](docs/screenshots/05-mvp.png) |
| **复查需求边界、系统架构与数据库设计** | [产品需求文档 PRD](docs/01-requirements/02-产品需求文档-PRD.md) · [技术选型](docs/02-design/技术选型与决策.md) · [系统与数据库设计](docs/02-design/系统与数据库设计.md) · [API 说明](docs/02-design/API.md) |
| **核查测试证据、逐题评测数据与演进复盘** | [测试与评测报告](docs/05-testing/测试报告.md) · [评测数据集与口径](evaluation/README.md) · [演进与问题复盘](docs/04-iterations/演进与问题复盘.md) |
| **部署持久化环境或准备项目讲解** | [部署与验收指南](docs/06-delivery/部署与验收.md) · [研发与交付总报告](docs/07-report/项目研发与交付报告.md) · [演示与文档导航](docs/README.md) |

---

## 适用边界与安全提示

- **仅限受信任本机运行**：当前版本的 API 与静态 PDF 目录未设用户登录与多租户鉴权，请仅绑定本机回环地址（`127.0.0.1`）在可信个人环境使用。
- **引用存在性校验 ≠ 语义蕴含保证**：引用校验器负责确认回答所引页码或块 ID 属于本次召回的证据集合，但无法单靠页码发现“引对页码却写错数值”的情形，也不是语义忠实度评分；使用任何生成结论前请点击卡片核对右侧 PDF 原文，尤其留意改写提问、表格与双栏排版。
- **当前版本能力边界**：仅在当前选定的单篇文字型 PDF 内工作；暂不包含扫描件 OCR（上传纯图片 PDF 会明确返回 `422` 提示）、跨论文综合综述与高并发多租户支持。
- **数据库升级备份**：PostgreSQL 与 pgvector 为可选项；升级或切换向量维度前请一并备份数据库与 PDF 目录，旧向量迁移会清空历史向量并需执行 `qaagent-reindex` 重建索引。
