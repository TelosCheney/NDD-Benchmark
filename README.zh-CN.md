# NDD Benchmark

[English](README.md) · [简体中文](README.zh-CN.md)

本套件对比节点决策图（NDD）与二元决策图实现，共 11 个可复现的任务。测量覆盖图构建、布尔运算、量化、关系积、模型检查和模型计数。NDD 将相邻布尔变量组成字段，外层图的边用 BDD 标记。CSV 分别记录外层节点和标签 BDD 节点。

**[原始测量 CSV](results/metrics.csv) · [全部图表](results/README.md) · [运行配置](results/run.json)**

## 参测库

| 名称 | 实现和调用方式 |
| --- | --- |
| **NDD** | 上游 `main` 的优化版 JNDD，锁定到 [NDD 子模块](libraries/ndd) 的提交。采用 SoA 节点存储、字段标签、运算缓存和计数及量化记忆化。 |
| **NDD-Origin** | 原版对象式 NDD 和原标签库。 [源码](libraries/ndd-origin) |
| **JDD** | 纯 Java BDD 实现，直接调用 Java API。 [源码](libraries/jdd) |
| **JavaBDD** | JavaBDD 的纯 Java 工厂。 [源码](libraries/javabdd) |
| **JavaBDD-C** | JavaBDD 接口通过 JNI 调用 BuDDy 原生工厂。 [JNI 源码](libraries/javabdd/buddy_jni.c) |
| **JSylvan** | Sylvan v1.4.1 的 Java 绑定，套件构建匹配的 JNI 库。 [源码](libraries/jsylvan) |
| **DD-BDD** | C# DecisionDiagrams 的 BDD 实现，由进程内 .NET 8 主机调用。 [源码](libraries/decisiondiagrams) |
| **BuDDy** | C++ 直接调用的原生 BDD 库。 [源码](libraries/buddy) |
| **CUDD** | 使用库内置补边的 BDD 实现。 [源码](libraries/cudd) |
| **Sylvan** | 支持补边的并行 BDD 库，本批使用 6 个 Lace worker。 [源码](libraries/sylvan) |
| **OxiDD-BDD** | OxiDD 的 Rust BDD 管理器，通过 C++ 绑定调用。 [源码](libraries/oxidd) |
| **Adiar-BDD** | 基于 TPIE 的外存 BDD 实现。 [源码](libraries/adiar) |

各库经过[适配器](backends/)接入共享的 C++ 任务。N-Queens 的 NDD、NDD-Origin、JavaBDD 和 JSylvan 使用原 Java 入口，其余后端使用 `nqueens/src/` 的逐对约束实现。全部任务直接由总仓管理。

## 测试项目和输入

| 任务 | 内容 |
| --- | --- |
| [N-Queens](nqueens/) | 统计 N×N 棋盘上 N 个互不攻击的皇后摆法。NDD 每行一个字段，测试 N=8–13 并核对已知答案。 |
| [Tic-Tac-Toe](benchmarks/tic-tac-toe/) | 在 4×4×4 棋盘上统计恰有 21 个 X 且无同色获胜线的终局。用自由格数控制规模，在构造基数约束时固定 O 格并按局部性合取棋盘线约束。 |
| [Game of Life](benchmarks/game-of-life/) | 在有限矩形上构造符号前驱关系，统计没有前驱的后态。测量变体无对称性限制。 |
| [Hamiltonian Cycle](benchmarks/hamiltonian-cycle/) | 用访问时间编码统计矩形网格中的无向哈密顿回路。 |
| [Knight’s Tour](benchmarks/knights-tour/) | 用二进制位置编码约束步进和不重复访问，统计有向开放骑士巡游。两版 NDD 都将相邻两步放进一字段。 |
| [CNF](benchmarks/cnf/) | 以平衡合取编译 DIMACS 子句。输入是 15 个自由变量驱动的异或递推，固定有 32,768 个模型，两版 NDD 每字段 4 个相邻变量。 |
| [Picotrav](benchmarks/picotrav/) | 从 BLIF 构造两种进位逻辑的同位宽加法器，逐一比较输出函数。横轴为位宽。 |
| [QBF](benchmarks/qbf/) | 构造并求解 QCIR 量化公式。每个存在量词变量必须等于两个相邻全称变量的异或。 |
| [Apply](benchmarks/apply/) | 读入并重建一对用交叉分组构造的基数约束图，分开测量 AND 和 OR。 |
| [RelProd](benchmarks/relprod/) | 对固定基数状态集和交错模加一关系测量 Next 和 Prev。Java 适配器通过等式投影完成变量复制。 |
| [McNet](benchmarks/mcnet/) | 构建 PNML 的独立开关异步网络，计算可达状态和死锁状态数。 |

[随库样例和数据清单](data/README.md) · [可复现实例生成器](suite/scale.py) · [实例选择](suite/instances.py)

## 结果解读

<!-- RELEASE-COMPARISONS:BEGIN -->
<!-- RELEASE-COMPARISONS:END -->

## 测量口径

- 同一任务的各后端使用相同输入和变量序，关闭动态重排。两版 NDD 的字段分组一致。Sylvan、JSylvan 各用 6 个 worker，其余用 1 个。
- 容器内存上限为 16 GiB，关闭 swap。CSV 记录每个后端的内存配置和进程峰值 RSS，后者包含启动、导入及结果核对。
- 每项进程限时 500 秒。达到资源限制时，图中对应点留空，CSV 记录实测状态和日志。随后跳过该后端更大的可比较实例。
- N-Queens 包含初始化，Apply 和 RelProd 分开画纯运算时间和进程总耗时，McNet 包含转移系统构建。保留可用的分相耗时和节点统计。
- 规模按新版 NDD 实测选择。规模依赖于各库都能核对的输入范围时，保留精确范围内的最大档，并在图表总览说明。

## 运行方法

需要 Linux 或 WSL、Docker、Git 和 Bash。初始化固定版本并构建工具链容器，DD-BDD 额外需要安装到 `.build/` 的 .NET 8 SDK。

```sh
git clone --recurse-submodules https://github.com/TelosCheney/NDD-Benchmark.git
cd NDD-Benchmark
docker build -t ndd-benchmark-toolchain:local .
scripts/bootstrap_dotnet
scripts/container python3 scripts/run_benchmarks.py --profile smoke --jobs 6 --output .build/smoke
```

用独立输出目录复跑完整发布矩阵并生成图表。

```sh
scripts/container python3 scripts/run_benchmarks.py --profile scale \
  --scale-config suite/release-scales.json --ttt-layout localized --ttt-field-width 8 \
  --cnf-field-width 4 --knights-field-steps 2 --sylvan-workers 6 \
  --timeout 500 --skip-after-timeout --jobs 6 --output results/reproduction
scripts/container python3 scripts/publish_scale_results.py results/reproduction --release
```

使用 `--benchmark`、`--instance` 和 `--targets` 选子集。也可用单任务入口，例如 `scripts/container benchmarks/tic-tac-toe/scripts/run --targets NDD JDD`。已有目标二进制时可以用 `--no-build`。发布批次的输入随仓提供或离线生成，其他 profile 可用 `scripts/fetch_data.py` 导入数据。 [数据说明](data/README.md)

## 目录和来源

| 目录 | 内容 |
| --- | --- |
| `benchmarks/`、`nqueens/` | 各任务实现、样例和入口 |
| `libraries/` | 第三方库固定提交和原 Java/.NET 源码 |
| `backends/` | 原生、Java 和 .NET 适配器 |
| `suite/` | 构建、实例选择和输入生成 |
| `data/` | 外部数据清单和本机数据缓存 |
| `results/` | 发布 CSV、运行配置、日志和图表 |

迁入的工作负载保留许可证和精确版本信息，局部修改随任务源码维护。 [源码来源和许可证](suite/native/README.md)
