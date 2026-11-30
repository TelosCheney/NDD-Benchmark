# Benchmark 输入数据

- `benchmarks/<任务>/data/` 保存可随仓离线运行的小规模样例。网格类任务的输入由尺寸与固定约束确定。
- `data/local/` 保存本机下载、导入和生成的输入，包括 `archives/`、`qbf/`、`mcnet/`、`picotrav/` 和 `scale-v*/`。现有文件从原 `.data/` 原样迁入。
- [manifest.json](manifest.json) 列出外部归档及校验值。[fetch_data.py](../scripts/fetch_data.py) 按清单下载或导入，来源保存在 `data/local/provenance.json`。
- [instances.py](../suite/instances.py) 选择样例、变量顺序和已知答案。[scale.py](../suite/scale.py) 生成尺度实验输入。运行时也可用 `--data-dir` 指向其他输入目录。

历史日志保留测量时的文件路径。当前输入以 runner 记录的 SHA-256 和实例 ID 对应。
