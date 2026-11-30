# Picotrav

构建多份 BLIF 电路的输出图，对应比较输出是否等价。尺度实例使用两种进位加法器电路。

- 实现位于 [picotrav.cpp](src/picotrav.cpp)。
- [随库样例](data/)位于本目录。 [实例清单](../../suite/instances.py) · [尺度与生成规则](../../suite/scale.py)
- 从仓库根目录运行。结果在本任务目录的 `results/` 下。

```sh
scripts/container benchmarks/picotrav/scripts/run --profile smoke --targets NDD BuDDy
```

[上游源码](https://github.com/SSoelvsten/bdd-benchmark/blob/3c521e1/src/picotrav.cpp)
