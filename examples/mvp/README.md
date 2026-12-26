# 独立命令行 MVP

这是从项目目标回溯提炼的教学原型。Python 3.12 下只需要 PyMuPDF。可单独复制本目录，并提供任意有文本层的 PDF。

在仓库根目录运行

```powershell
py -3.12 -m pip install -r examples/mvp/requirements.txt
py -3.12 examples/mvp/demo.py examples/papers/field-study.pdf "What was the retrieval precision?"
```

预期摘录包含 87 percent 和 [p.2]。改问 "volcanic ash?" 应返回 Insufficient evidence. 。按文本块计算去停用词后的交集大小，相同分数取最早块。它不处理同义改写、图像或跨页推理。
