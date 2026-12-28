# PaperQAAgent 1.0 交付导航

**2026-12-28 工作台更新**　[发布说明](06-delivery/ReleaseNotes.md)　[交互问题复盘](04-iterations/演进与问题复盘.md)　[回归结果](05-testing/测试报告.md)　[复测步骤](06-delivery/部署与验收.md)

**先体验**　[安装与使用](USAGE.zh-CN.md)　[六页合成样本](../examples/papers/field-study.pdf)　[演示问题](../examples/questions/README.md)

**读报告**　[PDF](07-report/项目研发与交付报告.pdf)　[Word](07-report/项目研发与交付报告.docx)　[Markdown](07-report/项目研发与交付报告.md)

|阶段|交付物|
|---|---|
|01 需求分析|[背景](01-requirements/01-项目立项与背景.md)　[PRD](01-requirements/02-产品需求文档-PRD.md)　[场景](01-requirements/03-用户场景与业务流程.md)　[追踪矩阵](01-requirements/04-需求追踪矩阵.md)|
|02 技术设计|[技术决策](02-design/技术选型与决策.md)　[架构与数据字典](02-design/系统与数据库设计.md)　[图册与图源](diagrams/README.md)　[API](02-design/API.md)　[OpenAPI](02-design/openapi.json)|
|03 MVP|[独立原型](../examples/mvp/README.md)　[实测与局限](03-mvp/原型验证.md)　[运行记录](screenshots/05-mvp.png)|
|04 迭代|[更新日志](../CHANGELOG.md)　[问题复盘](04-iterations/演进与问题复盘.md)|
|05 评测|[测试报告](05-testing/测试报告.md)　[验证输出](05-testing/验证输出.txt)　[评测脚本与口径](../evaluation/README.md)　[逐题明细](../evaluation/results/offline.json)|
|06 交付|[部署与验收](06-delivery/部署与验收.md)　[发布说明](06-delivery/ReleaseNotes.md)　[CI 模板](06-delivery/verify.yml)　[交接入口](../Assistant.md)|
|07 结项|[研发与交付报告](07-report/项目研发与交付报告.md)|

## 三分钟演示

1. [工作台](screenshots/01-workspace.png)打开后上传合成样本，确认[页数和状态](screenshots/02-reading.png)。
2. 输入 What was the retrieval precision?。对照[证据跳转](screenshots/03-citation.png)，指出 87 percent 和 74 percent 对应不同条件。
3. 改问 Who funded the orchard survey?。解释为什么有相关卡片仍不能断言资金来源。打开[设置](screenshots/04-settings.png)说明本地摘录与远程生成的区别。
4. 缩窄窗口，在[问答页](screenshots/06-mobile-chat.png)点击引用，核对[手机阅读器](screenshots/07-mobile-reader.png)的页码和高亮。再用“新对话”和历史下拉框演示同一篇论文的会话切换。
