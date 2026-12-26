# PaperQAAgent 更新记录

## 1.0.0（2026-12-26）

- 首次整理为可独立分发的本地版本。新增离线启动、合成论文、最小原型、可重复评测和验收脚本。
- 使用所选本地文件直接渲染，修复重复点击同一引用与跨论文状态问题。浏览器密钥默认不持久化。
- 处理无文字 PDF 和索引异常。新库直接登记已包含的向量变更，保留旧迁移。hash 过滤无有效词重叠的候选。
- 交付可编辑图、使用手册、报告与自动化模板。实际限制见[测试报告](docs/05-testing/测试报告.md)。

## 可追踪基线

|日期|提交|记录|
|---|---|---|
|2026-12-26|[c29d979](https://github.com/Dithob/PaperQAAgent/commit/c29d979)|交付功能、评测与数据库验收脚本|
|2026-12-26|[ebb13f1](https://github.com/Dithob/PaperQAAgent/commit/ebb13f1)|交付前工作区快照，含流式问答、引用校验、检索和前端升级。日期是归档日期|
|2026-08-07|[365cea4](https://github.com/Dithob/PaperQAAgent/commit/365cea4)|多供应商 Embedding 和 LLM 适配|
|2026-08-06|[a618fec](https://github.com/Dithob/PaperQAAgent/commit/a618fec)|增加交接文档|
|2026-06-16|[8570d70](https://github.com/Dithob/PaperQAAgent/commit/8570d70)|项目改名|
|2026-06-12|[1b8da0d](https://github.com/Dithob/PaperQAAgent/commit/1b8da0d)|初始可追溯版本|

未为早期提交追加虚构的版本号。最小 CLI 是本轮回溯提炼的演示产物。
