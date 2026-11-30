# Game of Life

给定后态网格，在自由边界下统计无前驱状态。尺度实验使用无对称限制。

- 实现位于 [game-of-life.cpp](src/game-of-life.cpp)。
- 网格尺寸、固定格和已知答案在实例清单中定义。 [实例清单](../../suite/instances.py) · [尺度与生成规则](../../suite/scale.py)
- 从仓库根目录运行。结果在本任务目录的 `results/` 下。

```sh
scripts/container benchmarks/game-of-life/scripts/run --profile smoke --targets NDD BuDDy
```

[上游源码](https://github.com/SSoelvsten/bdd-benchmark/blob/3c521e1/src/game-of-life.cpp)
