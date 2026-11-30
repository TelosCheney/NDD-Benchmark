# Tic-Tac-Toe

在 4×4×4 棋盘上统计无全 X 或全 O 获胜线的终局。尺度实验固定 21 个 X，以预设为 O 的格子数调整规模。

- 实现位于 [tic-tac-toe.cpp](src/tic-tac-toe.cpp)、[tictactoe_layout.h](src/tictactoe_layout.h)。
- 网格尺寸、固定格和已知答案在实例清单中定义。 [实例清单](../../suite/instances.py) · [尺度与生成规则](../../suite/scale.py)
- 从仓库根目录运行。结果在本任务目录的 `results/` 下。

```sh
scripts/container benchmarks/tic-tac-toe/scripts/run --profile smoke --targets NDD BuDDy
```

[上游源码](https://github.com/SSoelvsten/bdd-benchmark/blob/3c521e1/src/tic-tac-toe.cpp)
