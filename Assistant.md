# Purper 2.0 开发交接

从 [交付导航](docs/README.md) 开始。[交付前交接记录](https://github.com/Dithob/PaperQAAgent/blob/ebb13f1/Assistant.md)保留旧版开发背景，其中默认向量模型、浏览器密钥持久化、测试计数与流式状态以本版本为准。

## 关键入口

|改动目标|先读文件|回归重点|
|---|---|---|
|启动与配置|scripts/start.ps1、apps/api/app/core/config.py|PAPERQA_OFFLINE、根目录 .env、存储路径|
|元数据与上传|app/api/papers.py、services/paper_sources.py、import_service.py、document_service.py、pdf_service.py|过滤、去重、超时、无文字、部分导入|
|检索与分块|services/retrieval.py、storage.py、postgres_storage.py、embedding.py|查询与索引同模型、分数阈值、离线有效词约束|
|问答和验证|services/paper_agent.py、llm_providers.py、citation_verifier.py、evidence_builder.py|流式中断、结构化引用、修订和拒答|
|问答与阅读|apps/web/app/page.tsx、components/AgentChat.tsx、DocumentViewer.tsx、PdfReader.tsx、StructuredDocReader.tsx|切换会话后检查发送目标、重复定位、隐藏阅读器适宽、Word 表格和源码行定位、本地文件不重复下载|
|语言与配置|apps/web/lib/i18n.tsx、components/SearchPanel.tsx、SettingsPanel.tsx|中英文布局、检索乱序、测试结果与当前模型一致、重开设置时密钥隐藏|
|迁移|infra/init.sql、infra/migrations、services/migrations.py|新库登记 001–003、旧库默认 PDF、重连读回 locator、按格式重建|

## 维护约定

1. 保留用户 .env；测试使用合成材料。切换远程模型会把对应文本发送给服务商。
2. 先运行 scripts/test.ps1，再用生产模式运行 node scripts/browser-regression.cjs。需要更新截图时运行 node scripts/browser.cjs，覆盖中英文两套界面图。OpenAPI 随路由变更重新导出。
3. 变更召回时同时看覆盖和误拒，复查 evaluation/results 中每个问题。新增独立留出集后再讨论泛化。
4. 新增数据库迁移应使用新文件名。不要修改已经登记的历史 SQL。旧库升级前应备份并在副本演练。
5. 前端下方的 Local fallback 指未选用浏览器模型。服务端若配置默认模型仍可生成回答，应以最终事件的 provider 和 model 为准。

[部署与验收](docs/06-delivery/部署与验收.md)说明命令、测试范围和未验证项。
