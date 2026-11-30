# RelProd

读取序列化状态集和转移关系，测量单次 Next 和 Prev。

- 实现位于 [relprod.cpp](src/relprod.cpp)。
- [随库样例](data/)位于本目录。 [实例清单](../../suite/instances.py) · [尺度与生成规则](../../suite/scale.py)
- 从仓库根目录运行。结果在本任务目录的 `results/` 下。

```sh
scripts/container benchmarks/relprod/scripts/run --profile smoke --targets NDD BuDDy
```

[上游源码](https://github.com/SSoelvsten/bdd-benchmark/blob/3c521e1/src/relprod.cpp)
