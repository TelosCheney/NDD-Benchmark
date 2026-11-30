# CNF-to-DD

按 DIMACS 的变量和子句顺序，用平衡合取构建 DD。尺度实例由异或递推约束生成。

- 实现位于 [cnf.cpp](src/cnf.cpp)。
- [随库样例](data/)位于本目录。 [实例清单](../../suite/instances.py) · [尺度与生成规则](../../suite/scale.py)
- 从仓库根目录运行。结果在本任务目录的 `results/` 下。

```sh
scripts/container benchmarks/cnf/scripts/run --profile smoke --targets NDD BuDDy
```

[上游源码](https://github.com/SSoelvsten/bdd-benchmark/blob/3c521e1/src/cnf.cpp)
