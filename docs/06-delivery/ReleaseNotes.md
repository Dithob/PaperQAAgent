# PaperQAAgent 1.0.0

本地单篇论文工作台。Windows 安装 Python 3.12 和 Node.js 24 后，在源码包根目录运行 scripts/setup.ps1，再运行 scripts/start.ps1。打开 http://127.0.0.1:3000 并上传 examples/papers/field-study.pdf。演示无需模型密钥。模型模式和数据库为可选配置。

本版包含可独立运行的最小原型、问答和引用跳转、原始评测数据、七张可编辑架构图、自动化脚本与中文交付报告。后端 68 项测试通过，前端 lint、类型和生产构建通过。浏览器及嵌入式数据库链路已验证。

请仅在受信任的本机使用。旧数据库迁移会清空待重建的向量，升级前保存数据库和 PDF 备份。引用只检查来源关联。语义改写及缺少证据的问题仍需读者核查。Docker PostgreSQL 16 和 GitHub Actions 尚未验收。
