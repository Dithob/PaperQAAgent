# Purper（原 PaperQAAgent）更新记录

## Agent 交互与研究任务优化（2026-12-30，工作区未发布）

- 支持项目级会话、连续追问、多文档对比、切换原文定位和可管理的长期记忆。
- 自研执行器支持研究计划、并行分篇检索、证据缺口补检、引用校验与实时进度。可暂停、继续、停止及刷新重订阅，PostgreSQL 可跨进程恢复已保存步骤。
- 本地摘录仅保留实际使用的引用。缺少所问维度时提示缺失，开放式对比优先采用与主题匹配的证据。
- 增加 [45 场景评测](evaluation/results/agent-current/index.html)和基线比较。参阅[使用说明](docs/USAGE.zh-CN.md)、[指标口径](evaluation/README.md)和[验收结果](docs/05-testing/测试报告.md)。

## Purper 2.0 品牌与多格式升格（2026-12-28）

- **品牌焕新（Purper · Purple Pepper）**：正式启用「三牌顺扇 + 小紫椒」矢量品牌图标（`apps/web/app/icon.svg`、`docs/brand/`）、皇家茄墨紫与松石青绿主题色体系、格式专属椒标组件（`FormatPepperBadge`）及双语产品文案。
- **多格式原生溯源问答（PDF + Word + Markdown / TXT）**：新增 `DocumentService` 与 `003_purper_multiformat.sql` 平滑迁移，支持 `.pdf`（页码 + `bbox`）、`.docx`（OOXML 章节、段落与表格锚点 `[¶Y]`）、`.md / .txt`（行号区间 `[Lx-y]`）解析索引与多态严格引用校验。
- **右侧双模阅读器**：新增 `DocumentViewer` 与 `StructuredDocReader`，按文档格式自动切换 `PDF.js` 画布或结构化段落/表格/行号高亮视图，点击行内胶囊或证据卡片即可原位滚动高亮。
- 工作台新增明暗主题和当前会话的锚点列表。Word 表格单独定位，文本跨逻辑页保留全局行号，严格模式拒绝跨越未召回区域的引用。
- 更新 [API 契约](docs/02-design/API.md)、[四格式样例](examples/questions/README.md)、[使用说明](docs/USAGE.zh-CN.md)及[项目介绍与面试手册](docs/08-project-intro/项目介绍与面试手册.md)。本地验证含 75 项 pytest、22 组布局检查和两种临时数据库场景，范围见[测试报告](docs/05-testing/测试报告.md)。

## main 分支更新（2026-12-28，未单独发版）

[65250e5](https://github.com/Dithob/PaperQAAgent/commit/65250e5178bc76161613ad14c737f7a14407d501) 在 [v1.0.0](https://github.com/Dithob/PaperQAAgent/tree/v1.0.0) 之后更新了前端和浏览器测试。原标签与发行包保持不变。

- 新增中英文切换、拖拽上传、推荐问题、历史会话、行内页码定位和证据卡片。窄屏可在文献库、问答与 PDF 之间切换。
- 修复快速切换会话或加载失败造成的消息错位。搜索与模型测试忽略过期响应，恢复默认后模型状态保持一致，关闭设置时重新遮罩密钥。
- 修复三栏下发送按钮被裁切、用户输入被识别为引用和隐藏阅读器适宽失效。回答完成后，窄屏用户可以自行选择何时查看证据。
- 新增 [浏览器交互回归](scripts/browser-regression.cjs)，更新[截图采集](scripts/browser.cjs)和[交付报告](docs/07-report/项目研发与交付报告.md)。68 项后端测试及 22 组语言与宽度检查通过。[复测范围](docs/05-testing/测试报告.md)

## 1.0.0（2026-12-26）

- 首次整理为可独立分发的本地版本。新增离线启动、合成论文、最小原型、可重复评测和验收脚本。
- 使用所选本地文件直接渲染，修复重复点击同一引用与跨论文状态问题。浏览器密钥默认不持久化。
- 处理无文字 PDF 和索引异常。新库直接登记已包含的向量变更，保留旧迁移。hash 过滤无有效词重叠的候选。
- 交付可编辑图、使用手册、报告与自动化模板。实际限制见[测试报告](docs/05-testing/测试报告.md)。

## 可追踪基线

|日期|提交|记录|
|---|---|---|
|2026-12-28|[65250e5](https://github.com/Dithob/PaperQAAgent/commit/65250e5)|双语工作台、会话与阅读器修复、浏览器回归|
|2026-12-26|[fcd0e73](https://github.com/Dithob/PaperQAAgent/commit/fcd0e73)|v1.0.0 交付资料与离线测试隔离|
|2026-12-26|[c29d979](https://github.com/Dithob/PaperQAAgent/commit/c29d979)|交付功能、评测与数据库验收脚本|
|2026-12-26|[ebb13f1](https://github.com/Dithob/PaperQAAgent/commit/ebb13f1)|交付前工作区快照，含流式问答、引用校验、检索和前端升级。日期是归档日期|
|2026-08-07|[365cea4](https://github.com/Dithob/PaperQAAgent/commit/365cea4)|多供应商 Embedding 和 LLM 适配|
|2026-08-06|[a618fec](https://github.com/Dithob/PaperQAAgent/commit/a618fec)|增加交接文档|
|2026-06-16|[8570d70](https://github.com/Dithob/PaperQAAgent/commit/8570d70)|项目改名|
|2026-06-12|[1b8da0d](https://github.com/Dithob/PaperQAAgent/commit/1b8da0d)|初始可追溯版本|

未为早期提交追加虚构的版本号。最小 CLI 是本轮回溯提炼的演示产物。
