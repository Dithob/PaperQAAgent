# HTTP 与 SSE 接口

默认服务地址为 http://127.0.0.1:8000 ，可在 /docs 交互测试。[OpenAPI 1.0.0 快照](openapi.json)从 app.openapi() 直接生成，共 12 条路径。以下相对路径均从服务根开始。

|请求|参数摘要|关键结果|
|---|---|---|
|GET /health|无|status 为 ok，表示应用存活|
|GET /api/settings/llm/providers|无|供应商模板列表|
|POST /api/llm/test|LLMConfig|ok、message；会实际调用配置模型|
|GET /api/papers/search|q 至少 2 字符，source、year_from、year_to、limit、has_pdf|results 与 sources_status，逐源判断|
|POST /api/papers/import|doi、arxiv_id、semantic_scholar_id、openalex_id 或 pdf_url|检查 imported_pdf、message 和 paper.parse_status|
|POST /api/papers/upload|multipart file，可选 title、parse_immediately|paper.id、pages、chunks_count、pdf_asset|
|GET /api/papers/{paper_id}|UUID|元数据、页和文件信息|
|GET /api/papers/{paper_id}/chunks|query、limit|带排序分的文本块|
|POST /api/papers/{paper_id}/ask|question、top_k、session_id|一次性回答；未 ready 返回 409|
|POST /api/agent/chat/stream|paper_id、message、strict_citations、stream|text/event-stream|
|GET /api/agent/sessions|paper_id|当前论文会话|
|GET /api/agent/sessions/{session_id}/messages|paper_id|消息和引用，范围不匹配返回 404|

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

每个 SSE 事件用空行分隔，包含 event 和 data 字段。JSON 的 event、run_id、session_id、payload 对应同一执行。依次处理 run_started、tool_started、tool_finished，按需拼接 token 的 payload.delta。以 final.payload.answer 和 citations 替换暂显结果。error 事件也可能发生在 HTTP 200 后。无模型时不要求出现 token。

文件上传时格式或大小不符返回 400，不可读或无文本返回 422，部分索引配置和连接错误返回 502。PUBLIC_PDF_FILES 开启时还存在静态挂载 /files/pdfs/，不在 OpenAPI 路由清单内。只应在受信任本机使用。
