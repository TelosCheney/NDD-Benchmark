# Knight’s Tour

统计有向开放式骑士巡游。位置按访问步做二进制编码，两步一字段的变体可单独运行。

- 实现位于 [knights.h](src/knights.h)。
- 网格尺寸、固定格和已知答案在实例清单中定义。 [实例清单](../../suite/instances.py) · [尺度与生成规则](../../suite/scale.py)
- 从仓库根目录运行。结果在本任务目录的 `results/` 下。

```sh
scripts/container benchmarks/knights-tour/scripts/run --profile smoke --targets NDD BuDDy
```

[上游源码](https://github.com/SSoelvsten/bdd-benchmark/blob/b29ff3c/src/knights_tour.cpp)
