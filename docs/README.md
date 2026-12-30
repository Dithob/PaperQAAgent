# Purper 2.0 文档导航

上传 PDF、Word、Markdown 或 TXT，向单篇文档提问或按项目联合分析，点引用切换到对应原文。首次体验从[四种样例与核对位置](../examples/questions/README.md)开始。

**Agent 研究任务**　[项目、记忆与任务恢复](USAGE.zh-CN.md#61-在项目中对比论文)　[可视化评测报告](../evaluation/results/agent-current/index.html)　[题集与复跑说明](../evaluation/README.md)

**准备简历与面试**　[交互学习手册](08-project-intro/项目介绍与面试手册.html)　[可编辑介绍稿](08-project-intro/项目介绍与面试手册.md)　[逐题复算脚本](08-project-intro/trace.py)

**Purper 2.0 本地工作台**　[发布说明](06-delivery/ReleaseNotes.md)　[交互问题复盘](04-iterations/演进与问题复盘.md)　[回归结果](05-testing/测试报告.md)　[复测步骤](06-delivery/部署与验收.md)

**先体验**　[安装与使用](USAGE.zh-CN.md)　[六页合成样本](../examples/papers/field-study.pdf)　[演示问题](../examples/questions/README.md)

**PaperQAAgent 1.0 历史交付报告**　[PDF](07-report/项目研发与交付报告.pdf)　[Word](07-report/项目研发与交付报告.docx)　[Markdown](07-report/项目研发与交付报告.md)

|阶段|交付物|
|---|---|
|01 需求分析|[背景](01-requirements/01-项目立项与背景.md)　[PRD](01-requirements/02-产品需求文档-PRD.md)　[场景](01-requirements/03-用户场景与业务流程.md)　[追踪矩阵](01-requirements/04-需求追踪矩阵.md)|
|02 技术设计|[技术决策](02-design/技术选型与决策.md)　[架构与数据字典](02-design/系统与数据库设计.md)　[图册与图源](diagrams/README.md)　[API](02-design/API.md)　[OpenAPI](02-design/openapi.json)|
|03 MVP|[独立原型](../examples/mvp/README.md)　[实测与局限](03-mvp/原型验证.md)　[运行记录](screenshots/05-mvp.png)|
|04 迭代|[更新日志](../CHANGELOG.md)　[问题复盘](04-iterations/演进与问题复盘.md)|
|05 评测|[测试报告](05-testing/测试报告.md)　[首版验证输出](05-testing/验证输出.txt)　[评测脚本与口径](../evaluation/README.md)　[逐题明细](../evaluation/results/offline.json)|
|06 交付|[部署与验收](06-delivery/部署与验收.md)　[发布说明](06-delivery/ReleaseNotes.md)　[CI 模板](06-delivery/verify.yml)　[交接入口](../Assistant.md)|
|07 首版归档|[研发与交付报告](07-report/项目研发与交付报告.md)|
|08 项目讲解|[面试手册](08-project-intro/项目介绍与面试手册.md)　[交互练习](08-project-intro/项目介绍与面试手册.html)|

## 三分钟演示

1. [工作台](screenshots/01-workspace.png)打开后上传 [PDF 样本](../examples/papers/field-study.pdf)，确认[页数和状态](screenshots/02-reading.png)。
2. 输入 What was the retrieval precision?。对照[证据跳转](screenshots/03-citation.png)，指出 87 percent 和 74 percent 对应不同条件。
3. 换用 [Word 简报](../examples/papers/technical-brief.docx)和 [Markdown 笔记](../examples/papers/experiment-notes.md)，演示[表格定位](screenshots/08-word.png)与[行号定位](screenshots/09-markdown.png)。
4. 切回 PDF，缩窄窗口，在[问答页](screenshots/06-mobile-chat.png)点击引用，核对[手机阅读器](screenshots/07-mobile-reader.png)的页码和高亮。再用“新对话”和历史下拉框演示同一篇论文的会话切换。
