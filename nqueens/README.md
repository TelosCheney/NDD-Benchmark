# N-Queens

在 `N×N` 棋盘上统计互不攻击的皇后摆放方案。尺度实验用 N=8–13，已知答案在 [实例清单](../suite/scale.py) 中。

- [src/](src/) 保存两版 NDD、JavaBDD 和 JSylvan 的原项目 Java 入口，以及其他后端共用的 C++ 逐对约束入口。
- 本轮结果集中在[总仓 results](../results/README.md)，原项目的文档保留在本目录。[docs/](docs/) 保存其历史文档。
- [legacy/](legacy/) 保存原项目历史 runner 所用的 BuDDy、CUDD、Sylvan 和 NDD-reuse 快照。当前统一 runner 的库版本见 [libraries/](../libraries/README.md)。

从仓库根目录运行同一套基准。

```sh
scripts/container nqueens/scripts/run --profile scale --targets NDD NDD-Origin JSylvan
```

原项目脚本也可从 `nqueens/scripts/run_nqueens_benchmarks.py` 运行。它使用历史构建和选项，输出到本目录的 `results/`。
