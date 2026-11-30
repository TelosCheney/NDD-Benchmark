# Apply

按输入图文件测量 AND 与 OR，生成实例使用交叉分组的精确基数约束。

- 实现位于 [apply.cpp](src/apply.cpp)。
- [随库样例](data/)位于本目录。 [实例清单](../../suite/instances.py) · [尺度与生成规则](../../suite/scale.py)
- 从仓库根目录运行。结果在本任务目录的 `results/` 下。

```sh
scripts/container benchmarks/apply/scripts/run --profile smoke --targets NDD BuDDy
```

[上游源码](https://github.com/SSoelvsten/bdd-benchmark/blob/3c521e1/src/apply.cpp)
