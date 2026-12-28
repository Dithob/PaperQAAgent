# PaperQAAgent 1.0 中文手册

## 1. 快速体验

先运行第 3 至 5 节的安装与启动命令。上传 examples/papers/field-study.pdf，提问 What was the retrieval precision?。点击第 2 页证据卡片，在原文核对 87 percent。这个数值只存在于虚构样例。

![回答与页码联动](screenshots/03-citation.png)

## 2. 运行模式

|选择|配置与数据|适用场景|
|---|---|---|
|默认启动|memory、hash、.tmp/demo-pdfs，不读取根目录 .env|首次体验，不需供应商密钥|
|脚本加 -Configured|读取根目录 .env，默认文件位置 storage/pdfs|自选向量服务、服务端 LLM、数据库|
|直接运行 uvicorn|读取 .env 和当前进程环境变量|开发与错误排查|

演示模式仍允许用户主动搜索、导入远程论文或填写浏览器模型配置。需要完全本地处理时仅使用本地文件，并保持浏览器模型设置为空。应用没有鉴权。内存模式关闭进程后，问答和索引丢失，PDF 文件可能保留。

## 3. 安装

Windows 推荐 Python 3.12、Node.js 24 和 PowerShell 7。项目脚本要求 Node.js 至少 22.13。先打开仓库根目录。

```powershell
.\scripts\check.ps1
.\scripts\setup.ps1
```

首次安装会在 apps/api/.venv 创建 Python 虚拟环境，按约束文件安装开发依赖，并为前端运行 npm ci。仅在根目录没有 .env 时才会从示例复制。

## 4. 可选模型配置

新安装默认 EMBEDDING_PROVIDER=hash。这是词项哈希，无法稳定识别同义改写。以下是可选云端示例，需自行配置服务商凭据和账户可用的模型名。

```dotenv
EMBEDDING_PROVIDER=qwen
EMBEDDING_MODEL=qwen3.7-text-embedding
EMBEDDING_API_KEY=
EMBEDDING_DIMENSIONS=1024
LLM_PROVIDER=deepseek
LLM_API_KEY=
LLM_MODEL=
```

向量服务可选 openai、qwen、siliconflow、zhipu、openrouter、custom_openai、ollama 和 hash。缺少所需的远程密钥会导致建索引失败。切换模型后重建索引，在内存模式下重新上传即可。PostgreSQL 列维度为 1024。不要提交密钥。

## 5. 启动

```powershell
.\scripts\start.ps1
```

使用自定义 .env 时改用 `.\scripts\start.ps1 -Configured`。在 http://127.0.0.1:3000 打开工作台。服务端接口文档为 http://127.0.0.1:8000/docs 。退出用 Ctrl+C。

## 6. 界面

左侧搜索和上传，中间对话，右侧阅读。左右侧均可收起、拖宽。顶栏可切换中英文，刷新后保留界面语言。浏览器未设置模型时，输入框旁显示默认或本地回退，若服务端另有模型配置，实际提供方以回答头部为准。

窗口宽度不超过 1120 像素时，使用顶部标签切换文献库、论文问答与 PDF 原文。收到回答后可留在[问答页](screenshots/06-mobile-chat.png)继续阅读。点击回答里的有效页码或证据卡片后，进入[适宽的原文页](screenshots/07-mobile-reader.png)。

## 7. 搜索论文

1. 在左侧搜索框输入论文标题、关键词、DOI 或研究主题。
2. 选择检索源：
   - `All sources`：同时搜索所有开放源。
   - `OpenAlex`：广覆盖元数据搜索。
   - `Semantic Scholar`：引用、摘要和开放 PDF 信息。
   - `Crossref`：DOI 元数据校验。
   - `arXiv`：预印本和 arXiv PDF。
3. 可选填写起止年份。
4. 勾选 `PDF only` 可只看带 PDF 链接的结果。
5. 点击搜索按钮。
6. 搜索框下方会显示每个 source 的成功或失败状态。
7. 点击结果卡片中的 `Import` 导入论文。

搜索调用的是真实外部 API，不是 mock 数据。

## 8. 上传本地 PDF

1. 在文献库的本地上传区域选择或拖入 PDF 文件。
2. 可选填写论文标题。
3. 点击“上传并解析”。
4. 系统会保存 PDF、解析页面和文本块，并建立检索索引。

上传完成后阅读器直接读取选中的本地文件，不需要再次下载。

## 9. 阅读 PDF

右侧 PDF 阅读器支持：

- 上一页、下一页
- 放大、缩小、适合宽度、适合页面
- 点击当前页码输入目标页，按 Enter 跳转或 Esc 取消。超出范围时定位到第一页或末页
- 点击问答证据后自动跳到对应页
- 高亮证据文本块的大致位置（基于 PDF viewport 坐标变换，多栏与旋转页面可能存在偏差）
- 文本选择与复制（canvas 之上叠了一层 PDF.js text layer；页内搜索尚未提供）

## 10. 配置 LLM

点击右上角设置按钮打开[模型与推理配置](screenshots/04-settings.png)。切换提供商后，旧的连接测试结果将失效。关闭面板、切换提供商或恢复默认都会重新遮罩密钥。

可配置：

- Provider
- Model
- Custom model
- Base URL
- API Key
- Azure API version
- Temperature
- Max tokens

请求密钥会随模型测试或问答传到后端。默认只保留在当前页面内存中，刷新后需重新输入。只有显式开启 NEXT_PUBLIC_PERSIST_LLM_KEYS=true 时才保存在 localStorage。切换供应商将清空旧密钥。

支持的服务商：

- OpenAI
- Azure OpenAI
- Anthropic Claude
- Google Gemini
- DeepSeek
- Qwen / DashScope
- Moonshot / Kimi
- Zhipu GLM
- 火山方舟 Doubao / Seed
- 腾讯混元 Hunyuan
- MiniMax
- 硅基流动 SiliconFlow
- 阶跃星辰 StepFun
- xAI Grok
- Mistral
- OpenRouter
- Ollama / Local
- Custom OpenAI-compatible endpoint

如果没有配置可用 LLM，系统会使用本地降级回答，只根据检索片段整理证据摘要。

`.env` 中的 `OPENAI_API_KEY` 和 `OPENAI_CHAT_MODEL` 仍可作为服务端开发兜底配置。

除了 OpenAI 兜底，也可以在 `.env` 中配置任意厂商的服务端默认 LLM（前端未传入 `llm_config` 时生效）：

```env
LLM_PROVIDER=qwen
LLM_MODEL=qwen3.7-plus
LLM_API_KEY=sk-...
LLM_BASE_URL=
LLM_API_VERSION=
```

`LLM_PROVIDER` 取值与设置面板一致（`deepseek`、`qwen`、`zhipu`、`doubao`、`hunyuan`、`minimax`、`siliconflow`、`stepfun`、`xai`、`mistral`、`moonshot`、`openrouter`、`ollama` 等）；不填 `LLM_MODEL` 时使用该厂商的默认模型；`LLM_PROVIDER=openai` 时 Key 回退到 `OPENAI_API_KEY`。

## 11. 向论文提问

1. 确认当前论文状态为 `ready`。
2. 在中间 Agent 聊天框输入问题，并选择 reasoning level。
3. 点击 `Send`。
4. 系统会检索 PDF 中相关文本块，并在聊天区展示 planner、检索、证据构建、回答和引用校验步骤。
5. 回答下方会显示引用证据，包括页码、相关片段和检索分数。
6. 点击证据卡片可跳转到 PDF 对应页。

### 同一篇论文的多个会话

首轮问答后，点“新对话”开启空白会话。使用标题旁的下拉框可回到之前的提问。等待历史加载时暂时不能发送。若加载失败，界面保留原会话，请核对标题和消息后再追问。默认内存模式下重启服务会清空会话记录。

### 数据流

- 远程向量化会按批提交全文片段。生成模型只使用检索到的证据和相关上下文。
- 模型提示词要求忽略论文里的指令，仍需警惕异常输出。
- 未召回片段时直接拒答。召回无关片段时仍可能给出不相关的摘录。

### 引用校验与降级行为

问答框里的 `Strict citations` 开关决定引用校验失败后的处理方式：

| 模型返回 | 校验方式 | 严格模式（默认开启） | 非严格模式 |
| --- | --- | --- | --- |
| 结构化 JSON（`summary` + `claims`） | claim 级：每条 claim 必须引用本次证据中的 chunk id | 有任一条 claim 未绑定证据 → 先请求修订一次，仍不通过则替换为可核验的证据摘要 | 至少一条 claim 有证据即通过，答案按 claim 渲染，未绑定证据的 claim 不带页码 |
| 散文答案 | 页码级：检查 `[p.N]` 且页码来自本次证据 | 没有引用或引用越界 → 先请求修订一次，仍不通过则替换为证据摘要 | 只要有引用即通过 |

无论哪条路径，前端都只会看到渲染后的人类可读文本，不会看到模型返回的原始 JSON。发生修订或降级时，回答上方会显示"已按引用校验修正"徽标，回答模型标签里的百分比是**证据覆盖度**，衡量引用关联程度，不能视为结论正确率。

## 11.1 流式输出

提问默认走流式：Provider 生成过程中，文字会逐段出现在聊天区（带闪烁光标），此时内容是**暂定**的。等引用校验完成后，`final` 事件会用校验过的答案覆盖它——所以偶尔会看到文字被替换，这是设计行为而不是卡顿。Provider 不支持流式时会自动回退为一次性返回。


## 12. 数据库、检查与故障处理

- [安装、数据库备份和迁移、测试命令](06-delivery/部署与验收.md)
- [接口和状态码](02-design/API.md)
- 上传无文字的扫描件时，请先 OCR。远程索引异常时，检查密钥、地址、模型和维度。
- 搜索服务返回 429 时，可等待限流解除或使用其他来源。远程文件无法在阅读器打开时，可用已获授权的本地副本上传。
- 本版本没有多文献问答、登录、OCR 或完整的公式与图片理解。阅读前确认所选论文，引用后仍需核查原文。
