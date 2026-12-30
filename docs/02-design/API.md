# Purper 2.0 HTTP 与 SSE 接口

默认服务地址为 http://127.0.0.1:8000 ，可在 /docs 交互测试。[API 2.0.0 的 OpenAPI 快照](openapi.json)从 app.openapi() 直接生成，共 23 条路径。以下相对路径均从服务根开始。

|请求|参数摘要|关键结果|
|---|---|---|
|GET /health|无|status 为 ok，表示应用存活|
|GET /api/settings/llm/providers|无|供应商模板列表|
|POST /api/llm/test|LLMConfig|ok、message；会实际调用配置模型|
|GET /api/papers/search|q 至少 2 字符，source、year_from、year_to、limit、has_pdf|results 与 sources_status，逐源判断|
|POST /api/papers/import|doi、arxiv_id、semantic_scholar_id、openalex_id 或 pdf_url|检查 imported_pdf、message 和 paper.parse_status|
|POST /api/papers/upload|multipart file，可选 title、parse_immediately|paper.id、doc_format、pages、chunks_count、pdf_asset|
|GET /api/papers/{paper_id}|UUID|元数据、页和文件信息|
|GET /api/papers/{paper_id}/chunks|query、limit|带 score、locator 和可选 bbox 的片段|
|POST /api/papers/{paper_id}/ask|question、top_k、session_id|一次性回答；未 ready 返回 409|
|POST /api/agent/chat/stream|paper_id 或 project_id，另传 message、scope、stream 等|text/event-stream|
|GET /api/agent/runs/latest|session_id 与 paper_id 或 project_id|最近一次任务的摘要，无任务时返回 null|
|GET /api/agent/runs/{run_id}/events|同一范围，可选 after 或 Last-Event-ID|补发进度并保持 SSE 订阅|
|POST /api/agent/runs/{run_id}/{action}|同一范围，action 取 pause、resume 或 cancel|操作后的任务摘要|
|GET /api/agent/sessions|paper_id|当前文档的会话|
|GET /api/agent/sessions/{session_id}/messages|paper_id|消息和引用，范围不匹配返回 404|
|GET /api/papers|无|本地文档库的元数据|
|GET、POST /api/projects|创建时传 name|列出或建立项目|
|GET、POST /api/projects/{id}/documents|加入时传 document_ids 数组|返回成员列表，重复加入不改变原顺序|
|GET /api/projects/{id}/documents/{document_id}|可传 chunk_id|读原文详情并核对引用归属。来源已移除返回 404，片段已失效返回 410|
|GET /api/projects/{id}/sessions|项目 UUID|仅返回当前项目的会话|
|GET /api/projects/{id}/sessions/{session_id}/messages|项目与会话 UUID|返回消息、选中文档顺序、实际目标和引用快照|
|GET、POST /api/memories|查询参数或创建请求体指定范围|列出条目或创建生效记忆|
|PATCH、DELETE /api/memories/{memory_id}|查询参数指定范围|修改、确认、恢复或永久删除|

## 长期记忆

GET、PATCH、DELETE 的查询参数可传 `project_id` 或 `paper_id`，创建时把范围放在 POST 的 JSON 请求体中。两者互斥，都省略代表个人记忆。管理接口仅操作指定范围，跨范围修改、删除、引用来源返回 404。单用户实例内的范围校验不能替代身份认证。

```json
{
  "project_id": "00000000-0000-0000-0000-000000000001",
  "category": "technical_preference",
  "content": "模型评估优先报告宏平均 F1"
}
```

- 创建时替换为实际项目 UUID。类别还支持 `research_direction` 和 `research_history`。内容去空白后限 1–800 字符，疑似凭据会被拒绝。可同时传 `source_session_id` 和 `source_message_id`，文档和证据 ID 从同一范围的消息读取。
- PATCH 可改 `content`、`category`，或传 `{"status":"active"}` 确认候选或恢复旧方向。生效方向会替换当前范围的旧方向。删除返回 204，不删除源会话。`candidate` 与 `superseded` 条目仅在管理接口可见。
- 对话和单篇问答的 `memory_enabled` 默认开启，传 `false` 跳过本轮所有自动记忆读写。检索先过滤范围与状态，再按词项重合、类别、时间和范围排序，最多召回 6 条、正文共 1800 字符。仅个性化提问会将方向和偏好加入检索词。记忆不能作为论文引用。
- SSE 的 `memory_retrieved` 返回 `count` 和 `ids`，`memory_saved` 返回 `id`、`category` 和 `status`，`memory_unavailable` 表示本轮记忆读写失败，文档问答可继续。`final.payload.message_id` 是持久化的助手消息 ID。
- 默认内存库随进程释放。PostgreSQL 通过 `005_long_term_memory.sql` 保存条目、来源和状态。

## 项目会话示例

通过 POST /api/projects 创建项目，再将本地库的文档 ID 加入项目。向 POST /api/agent/chat/stream 发送以下请求，示例 UUID 需要换为实际返回值。

~~~json
{
  "project_id": "00000000-0000-4000-8000-000000000001",
  "scope": {
    "mode": "selected_documents",
    "document_ids": [
      "00000000-0000-4000-8000-000000000002",
      "00000000-0000-4000-8000-000000000003"
    ]
  },
  "message": "比较两篇论文的方法和实验结果",
  "stream": true
}
~~~

第二轮沿用 `project_id` 并传回 `session_id`，省略 `scope` 可恢复上次完成的选择。也可重新指定 `selected_documents`。编号从 1 开始，来源顺序以数组为准。`project_documents` 使用全部项目成员，`current_document` 需传 `active_document_id`。范围须包含 1–12 个不同的项目成员。切换范围后，历史仍可见，模型只接收最近一次范围变更之后的会话上下文。

- `run_started` 携带 `document_ids` 和 `target_ids`。前者是编号依据，后者是本轮实际目标，例如从三篇中挑出第三篇和第一篇。`task_started`、`task_completed` 按文档报告检索进度。
- `final.answer` 中的 `[D2-1]` 指向该条消息的 `citations` 中 `evidence_id=D2-1` 的条目。始终按 `document_id` 和 `chunk_id` 定位原文，再使用页码、坐标或原生锚点。`document_version` 记录文档更新时间。重建索引后应核对片段是否仍存在。
- 项目回答的 `confidence` 表示有引用的文档数占目标文档数的比例。它不能衡量结论正确性。模型返回的无效引用会被过滤，缺失的文档分析会用原文摘录补充。多文档综合阶段最多发起一次结构化模型请求，辅助规划另计，SSE 持续报告步骤，正文以最终事件提交。
- PostgreSQL 迁移 `004_project_conversations.sql` 新增项目成员关系和有序 UUID 数组。项目会话的 `paper_id` 留空，消息和运行通过会话归属项目。保留旧单篇会话，单篇论文删除不会级联删除项目会话。使用本地单用户环境，项目归属校验不提供多用户权限隔离。

## 客户端怎样解读文档和引用

`/api/papers`、`paper_id`、`scope=current_paper` 作为兼容名称保留。传入 paper_id 时只检索对应文档。`/import` 仍用于学术元数据和远程 PDF，四种本地格式统一走 `/upload`。本地上传响应中 `imported_pdf=true` 表示已保存文件，类型以 `paper.doc_format` 为准。`parse_immediately=false` 只保存文件并标为 `queued`，没有后台任务自动消费。

| `doc_format` | `paper.pages[].text` | `citations[].locator` | 前端操作 |
|---|---|---|---|
| `pdf` | 原页纯文本 | `pdf_bbox`，如 `p.2` | 按 `page_number` 翻页，有 `bbox` 再映射坐标。旧数据可能无 `locator` |
| `docx` | JSON 字符串，包含 `blocks`。块含 `index/type/text`，表格另含 `rows` | `docx_block`，如 `¶7`，含 `block_start/block_end/block_type` | 按全局块序号高亮，可包含标题、段落、列表、表格 |
| `markdown`、`txt` | JSON 字符串，含 `line_offset` 与 `lines` | `text_lines`，如 `L7-10`，含 `line_start/line_end` | 用 `line_offset + 数组下标` 还原源码行号，保留空行 |

序号从 1 起，区间包含两端。非 PDF 的 `page_number` 指逻辑分组，不能当作原文页码。`GET /chunks`、SSE `final.payload.citations`、一次性问答和会话历史共享定位字段。下例摘自 Markdown 样本的引用，省略了分数、正文和标识符。

```json
{
  "page_number": 1,
  "bbox": null,
  "locator": {
    "kind": "text_lines",
    "label": "L7-10",
    "page": 1,
    "line_start": 7,
    "line_end": 10,
    "section": "2. Multi-Format Recall & Verification Summary"
  }
}
```

## 最小请求

在项目根目录以 PowerShell 7 运行。服务由另一终端启动。

```powershell
$api = "http://127.0.0.1:8000/api"
$file = Get-Item examples/papers/field-study.pdf
$upload = Invoke-RestMethod -Method Post -Uri "$api/papers/upload" -Form @{file=$file}
$id = $upload.paper.id
$body = @{ paper_id=$id; message="Retrieval precision?"; stream=$true } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "$api/agent/chat/stream" -ContentType "application/json" -Body $body
```

## 会话与运行进度

单文档首次提问可以省略 `session_id`。追问时保持 `paper_id` 不变，并传回 `run_started.session_id`。省略会话 ID 会创建新会话。未知或跨文档会话返回 `error`，同一进程内对正在运行的会话重复提交也会被拒绝。普通问答接口遇到上述冲突时返回 HTTP 409。

### 刷新、暂停与恢复

1. 只提交一次 `POST /api/agent/chat/stream`。`run_started` 返回会话、任务和用户消息标识。浏览器断开只结束当前订阅，执行由服务端管理。会话中有运行或暂停的任务时不能提交下一轮。
2. 刷新后加载会话消息。若末条是用户消息，用 `GET /api/agent/runs/latest?session_id=…&project_id=…` 查询摘要。单篇改传 `paper_id`。任务的 `user_message_id` 必须与该消息匹配。`completed` 和 `pending` 是步骤 ID 列表，`revision` 是检查点版本号。范围不匹配返回 404。
3. 订阅 `GET /api/agent/runs/{run_id}/events`，附带相同查询范围。用 `after=0` 重建整轮进度，短暂断网可传最后一次收到的 `sequence`，或用 `Last-Event-ID` 请求头。两者取较大值，仅补发后续事件，超出已有进度返回 409。暂显的 `token` 没有游标，不持久化。恢复时丢弃旧草稿，以 `final` 为准。
4. 对同一任务 POST `pause` 暂停、`resume` 继续或 `cancel` 永久停止。`resume` 可在 JSON 请求体中直接传 `LLMConfig`。继续后重新 GET 订阅，历史暂停事件不会提前关闭新订阅。若任务已完成，读取返回的终态。跨进程控制冲突返回 409。

[后台执行器](../../apps/api/app/services/run_manager.py)与[检查点](../../apps/api/app/agent/checkpoint.py)通过 `run_id` 关联。PostgreSQL 启动时只接管 `running` 任务，`paused` 等待手动继续。检查点保存计划、补检、文档版本、剩余预算、已完成步骤的中间结果和恢复所需的消息 ID。提交工具结果时，同一事务更新步骤与检查点。完成、出错或停止后释放中间快照，保留进度和最终事件。内存模式仅在当前进程生效。部署使用单个 API 工作进程，多个实例间不转发暂停或停止指令。

每个 SSE 事件用空行分隔，JSON 包含 `event`、`run_id`、`session_id` 和 `payload`。客户端可忽略不认识的中间事件。

| 事件 | payload 内容与处理方式 |
|---|---|
| `run_started` | 记录本轮运行和会话 ID，核对文档范围 |
| `run_resumed` | 用 `completed` 恢复已完成步骤，`local_only` 表示临时模型配置不可用 |
| `paused`、`cancelled` | 本次订阅结束。前者可以继续，后者已经终止 |
| `context_loaded` | `message_count` 是本轮提交前会话中的消息数 |
| `query_rewritten` | 识别到追问时展示 `focus`，`query` 用于检索，历史记录保留用户原话 |
| `planning_started` | 研究任务正在拆分和选择工具 |
| `plan_created`、`plan_updated` | `source` 为 `local`、`model` 或 `fallback`。读取 `goal`、`intent`、`dimensions` 及完整的 `tasks`。每项含 `id`、`tool`、`depends_on` 和维度，文档任务另含 `document_id`、`index`、`title`。更新时按任务 ID 保留已有状态。`steps` 保留有序 ID 列表 |
| `task_started`、`task_completed` | 单篇检索分支的启动与完成。`name` 对应同一工具事件的任务 ID，勿重复计数 |
| `evidence_collected` | 首次报告总 `count`，补检时报告 `additional`，`missing` 以 D 编号为键更新各文档尚缺的维度 |
| `verification_started` | 开始检查引用，仍须等待最终结果 |
| `tool_started`、`tool_finished` | 按 `name` 更新步骤，查看 `ok`、耗时及检索的 `count` 和 `reused`。引用修订可能临时加入 |
| `token` | 拼接 `delta` 作为暂显内容，本地回答可以没有此事件 |
| `final` | 使用 `answer` 和 `citations` 替换暂显内容，剩余未执行步骤标为跳过 |
| `error` | 即使 HTTP 200 也可能收到此事件。连接结束且没有终态时，按中断处理 |

### 研究计划的执行边界

[规划器](../../apps/api/app/agent/planner.py)先解析任务类型。[工具注册表](../../apps/api/app/agent/tools.py)仅允许模型选择 `search_document`、`summarize_document`、`extract_method`、`extract_experiment`、`analyze_document`。每个目标编号恰好出现一次。模型只能提交独立根任务，维度须在白名单中，关键词须为问题中的原文。额外字段、未知工具、越界文档、重复目标、非空依赖和非法 JSON 均触发本地规划。OpenAI 使用 `plan_research` 原生函数调用，其他适配器通过 JSON Schema 描述计划格式。

[执行引擎](../../apps/api/app/agent/runtime.py)按阶段编排依赖。根任务最多并发 4 个，后续步骤依赖先前阶段，模型不能跳过证据检查、综合和引用校验。单篇检索失败时其余文档可继续。一个计划最多 20 个节点，最多追加 2 次定向补检，引用修订最多 1 次。辅助规划限时 12 秒，工具执行上限 30 秒，单篇与项目执行阶段的预算分别为 90 秒与 300 秒。速览模式不发起辅助规划和补检。

模型规划与本地规划共享检索能力。证据覆盖按中英文词项匹配，检查结果提示检索缺口，无法证明文档未讨论某主题。同名百分比不保证实验条件可比。进度事件只包含可观察的执行信息。历史执行表按步骤记录工具名、耗时和结果元数据，不记录模型密钥或原始规划响应。

[单文档工作流](../../apps/api/app/agent/single_document.py)支持四种意图。普通问答和追问通过相同的检索、证据整理、生成与校验节点。整理上轮回答时仅重排文本并保留原有引用，未重新校验。无法确定列表序号时请求澄清。后两条路径的 `confidence=0` 表示本轮未执行证据覆盖率计算。

[会话上下文](../../apps/api/app/agent/context.py)从当前会话提取最近三轮、首轮及部分较早问答的限长摘录。列表追问按序号匹配，能唯一定位的旧引用会在当前文档中重新读取。阅读器的下拉菜单只切换预览，左侧文档库切换问答目标。历史消息接口返回文本和引用，未结束的任务通过事件接口单独恢复进度。

## 上传错误与文件访问

- `400` 表示格式、大小、编码或文件特征校验失败，例如旧版 `.doc`、伪装的 DOCX 或二进制 TXT。默认最大上传 25 MiB，DOCX 另限制解压后总大小 40 MiB。
- `422` 可表示请求参数错误、不可读 PDF、DOCX 内部 XML 损坏或无法提取正文。`502` 包括部分向量配置、维度和连接错误。
- 开启 `PUBLIC_PDF_FILES` 时，`/files/pdfs/` 只提供 PDF，其他原文件不通过该路径下载。文档详情和会话接口没有登录保护，请仅在可信本机使用。
