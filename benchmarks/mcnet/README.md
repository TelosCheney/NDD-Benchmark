# McNet

按给定模型和更新规则测量异步可达性及死锁。文件型输入包括 1-safe PNML 和 BNET。

- 实现位于 [mcnet.cpp](src/mcnet.cpp)。
- [随库样例](data/)位于本目录。 [实例清单](../../suite/instances.py) · [尺度与生成规则](../../suite/scale.py)
- 从仓库根目录运行。结果在本任务目录的 `results/` 下。

```sh
scripts/container benchmarks/mcnet/scripts/run --profile smoke --targets NDD BuDDy
```

[上游源码](https://github.com/SSoelvsten/bdd-benchmark/blob/3c521e1/src/mcnet.cpp)
