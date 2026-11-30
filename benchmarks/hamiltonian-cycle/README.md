# Hamiltonian Cycle

统计普通网格的无向哈密顿回路。尺度实验使用按访问步编码，smoke 同时覆盖二进制编码。

- 实现位于 [hamiltonian.cpp](src/hamiltonian.cpp)。
- 网格尺寸、固定格和已知答案在实例清单中定义。 [实例清单](../../suite/instances.py) · [尺度与生成规则](../../suite/scale.py)
- 从仓库根目录运行。结果在本任务目录的 `results/` 下。

```sh
scripts/container benchmarks/hamiltonian-cycle/scripts/run --profile smoke --targets NDD BuDDy
```

[上游源码](https://github.com/SSoelvsten/bdd-benchmark/blob/3c521e1/src/hamiltonian.cpp)
