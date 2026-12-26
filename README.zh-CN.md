# PaperQAAgent 1.0

[English](README.md) · [全流程文档](docs/README.md) · [最终报告](docs/07-report/项目研发与交付报告.pdf) · [更新记录](CHANGELOG.md)

一个面向单篇论文的本地阅读工作台。选中 PDF、输入问题、点击引用，即可回到对应页核对原文。默认演示使用本地词项哈希与证据摘录。选择远程服务后，可使用模型向量和生成式回答。

![在第 2 页核对回答](docs/screenshots/03-citation.png)

## 首次运行

Windows 建议安装 Python 3.12、Node.js 24 和 PowerShell 7。安装依赖需要联网。请在仓库根目录操作。

```powershell
.\scripts\setup.ps1
.\scripts\start.ps1
```

打开 [工作台](http://127.0.0.1:3000)，上传 [内置样例](examples/papers/field-study.pdf)，等状态为 ready，再问 `What was the retrieval precision?`。点击 Page 2 查看 87 percent。该数字为测试材料中的虚构值。

默认脚本不读根目录 .env，使用内存和 .tmp/demo-pdfs。重启后会话与索引丢失，文件可能仍保留。要使用已有服务配置，请停止服务后运行 `.\scripts\start.ps1 -Configured`。静态 PDF 与 API 无用户鉴权，请仅在可信本机使用。

## 我想做什么

|任务|入口|
|---|---|
|了解启动、检索、模型与数据库配置|[中文手册](docs/USAGE.zh-CN.md)|
|只运行最小命令行原型|[独立 MVP](examples/mvp/README.md)|
|检查检索排名、弱匹配过滤及失败题|[评测与原始数据](evaluation/README.md)|
|复查代码设计、接口和架构图|[技术设计](docs/02-design/系统与数据库设计.md)、[API](docs/02-design/API.md)、[图册](docs/diagrams/README.md)|
|运行自动化与部署验收|[交付说明](docs/06-delivery/部署与验收.md)|
|核查历史|[真实提交与功能里程碑](docs/04-iterations/演进与问题复盘.md)|

当前版本只在所选论文内工作。页码校验无法判断论断是否被原文支持，尤其要人工复核改写问题、缺失事实、表格和多栏排版。未提供扫描件 OCR、多租户权限和跨论文综合。
