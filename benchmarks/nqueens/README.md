# N-Queens

在 `N×N` 棋盘上统计互不攻击的皇后摆放方案。尺度实验用 N=8–13，已知答案在 [实例清单](../../suite/scale.py) 中。

- [src/](src/) 保存两版 NDD、JavaBDD 和 JSylvan 的原项目 Java 入口，以及其他后端共用的 C++ 逐对约束入口。
- [NDD-Parallel 入口](src/ndd-parallel/) 使用同样的独热编码、行字段和约束合取顺序，通过上游原生接口运行。
- 本轮结果集中在[总仓 results](../../results/README.md)，原项目的文档保留在 [docs/](docs/)。
- [legacy/](legacy/) 保存原项目历史 runner 使用的库快照。当前统一 runner 的库版本见 [libraries/](../../libraries/README.md)。

从仓库根目录运行同一套基准。

```sh
scripts/container benchmarks/nqueens/scripts/run --profile scale --targets NDD NDD-Origin NDD-Parallel JSylvan
```

原项目的构建和选项记录在 [历史脚本](scripts/run_nqueens_benchmarks.py) 中。
