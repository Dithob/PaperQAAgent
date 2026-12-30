# Purper 2.0 演示问题

使用本地默认配置，无需密钥。每次选中一份文档，提问后点击行内引用，再点左侧「卷内命中锚点」复查。以下数值均为测试编写的虚构数据。

## Word 表格与笔记行号

| 上传文件 | 输入问题 | 核对位置 |
|---|---|---|
| [technical-brief.docx](../papers/technical-brief.docx) | What was the DOCX recall and median parse time? | [¶7 表格](../../docs/screenshots/08-word.png)的 DOCX 行写有 91 percent、42 ms |
| [experiment-notes.md](../papers/experiment-notes.md) | How far did unverified claims fall? | [L7-10](../../docs/screenshots/09-markdown.png) 的末行写有 2.4 percent |
| [harvest-log.txt](../papers/harvest-log.txt) | How many crates were in the orchard harvest? | L1-3 的第 2 行写有 310 crates |

## PDF 页码与拒答

切回 [field-study.pdf](../papers/field-study.pdf)，确认文档标题和证据列表也已切换。

1. 输入 What was the retrieval precision? 核对第 2 页的 87 percent。
2. 输入 Median search latency? 核对第 4 页的 42 milliseconds。点证据卡片、翻页、再次点同一张卡片。
3. 输入 Volcanic ash composition? 核对是否拒答。另问 Who funded the orchard survey? 检查系统能否识别同主题但缺乏依据的问题。

完整标注见 [20 题评测集](../../evaluation/datasets/questions.json)。
