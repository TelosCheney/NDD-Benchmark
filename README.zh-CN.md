# NDD Benchmark

[English](README.md) · [简体中文](README.zh-CN.md)

本套件在 11 个任务上比较节点决策图（NDD）与二元决策图（BDD），覆盖组合搜索、符号模型检查和常用决策图运算。NDD 将相邻布尔变量组成字段，并用 BDD 标记外层图的边。工作负载提供节点统计时，CSV 分别记录外层节点和标签 BDD 节点。

**[全部静态图](results/README.md) · [交互图表](results/explorer.html) · [原始测量 CSV](results/metrics.csv) · [运行配置](results/run.json)**

每个任务都有六张基础图。运行时间和峰值 RSS 各提供线性图与对数图，另有累计创建节点和结束时驻留节点的对比图。下载 `explorer.html` 后用浏览器打开，即可离线筛选参测库、查看逐档数值。 [节点统计 CSV](results/node-statistics.csv)

[参测库](#参测库) · [测试项目和输入](#测试项目和输入) · [结果解读](#结果解读) · [运行方法](#运行方法)

## 参测库

| 名称 | 实现和调用方式 |
| --- | --- |
| **NDD** | `XJTU-NetVerify/NDD` 的优化版 JNDD，锁定到上游 `main` 的 `0e0512ae`。采用 SoA 节点存储、字段标签、运算缓存以及计数和量化记忆化。 [NDD 子模块](libraries/ndd) |
| **NDD-Parallel** | 基于 `parallel` 分支的原生并行 NDD 引擎，锁定到 `1370463`，使用普通 BDD 标签和 6 个 Lace worker。 [并行 NDD 子模块](libraries/ndd-parallel) |
| **NDD-Origin** | 原版对象式 NDD 和原标签库。 [源码](libraries/ndd-origin) |
| **JDD** | 纯 Java BDD 实现，直接调用 Java API。 [源码](libraries/jdd) |
| **JavaBDD** | JavaBDD 的纯 Java 工厂。 [源码](libraries/javabdd) |
| **JavaBDD-C** | JavaBDD 接口通过 JNI 调用 BuDDy 原生工厂。使用 BuDDy 标准节点布局，支持超过 1,023 个变量的实例。 [JNI 源码](libraries/javabdd/buddy_jni.c) |
| **JSylvan** | Sylvan v1.4.1 的 Java 绑定，套件构建匹配的 JNI 库。 [源码](libraries/jsylvan) |
| **DD-BDD** | C# DecisionDiagrams 的 BDD 实现，由进程内 .NET 8 主机调用。 [源码](libraries/decisiondiagrams) |
| **BuDDy** | C++ 直接调用的原生 BDD 库。 [源码](libraries/buddy) |
| **CUDD** | 使用库内置补边的 BDD 实现。 [源码](libraries/cudd) |
| **Sylvan** | 支持补边的并行 BDD 库，本批使用 6 个 Lace worker。 [源码](libraries/sylvan) |
| **OxiDD-BDD** | OxiDD 的 Rust BDD 管理器，通过 C++ 绑定调用。 [源码](libraries/oxidd) |
| **Adiar-BDD** | 基于 TPIE 的外存 BDD 实现。 [源码](libraries/adiar) |

各库经过[适配器](backends/)接入共享的 C++ 任务。N-Queens 的 NDD、NDD-Origin、JavaBDD 和 JSylvan 使用原 Java 入口。NDD-Parallel 使用与串行入口一致的独热编码、行字段和约束合取顺序，其余后端使用 `benchmarks/nqueens/src/` 的逐对约束实现。`libraries/` 下的 Git 子模块锁定各决策图库及其构建依赖的版本。

## 测试项目和输入

| 任务 | 内容 |
| --- | --- |
| [N-Queens](benchmarks/nqueens/) | 统计 N×N 棋盘上 N 个互不攻击的皇后摆法。NDD 每行一个字段，测试 N=8–13 并核对已知答案。 |
| [Tic-Tac-Toe](benchmarks/tic-tac-toe/) | 在 4×4×4 棋盘上统计恰有 21 个 X 且无同色获胜线的终局。用自由格数控制规模，在构造基数约束时固定 O 格并按局部性合取棋盘线约束。 |
| [Game of Life](benchmarks/game-of-life/) | 在有限矩形上构造符号前驱关系，统计没有前驱的后态。网格无对称性限制，各版 NDD 均对单次存在量化调用做记忆化。 |
| [Hamiltonian Cycle](benchmarks/hamiltonian-cycle/) | 用访问时间编码统计矩形网格中的无向哈密顿回路。 |
| [Knight’s Tour](benchmarks/knights-tour/) | 用二进制位置编码约束步进和不重复访问，统计有向开放骑士巡游。各版 NDD 将相邻两步放进一字段。 |
| [CNF](benchmarks/cnf/) | 以平衡合取编译 DIMACS 子句。输入是 15 个自由变量驱动的异或递推，固定有 32,768 个模型，各版 NDD 每字段 4 个相邻变量。 |
| [Picotrav](benchmarks/picotrav/) | 从 BLIF 构造两种进位逻辑的同位宽加法器，逐一比较输出函数。横轴为位宽。 |
| [QBF](benchmarks/qbf/) | 构造并求解 QCIR 量化公式。每个存在量词变量必须等于两个相邻全称变量的异或。 |
| [Apply](benchmarks/apply/) | 读入并重建一对用交叉分组构造的基数约束图，分开测量 AND 和 OR。 |
| [RelProd](benchmarks/relprod/) | 对固定基数状态集和交错模加一关系测量 Next 和 Prev。Java 适配器通过等式投影完成变量复制。 |
| [McNet](benchmarks/mcnet/) | 构建 PNML 的独立开关异步网络，计算可达状态和死锁状态数。 |

[随库样例和数据清单](data/README.md) · [可复现实例生成器](suite/scale.py) · [实例选择](suite/instances.py)

## 结果解读

发布结果覆盖 **57 个实例、13 个后端**。NDD 和优化后的 NDD-Parallel 均完成全部 57 个实例。合并 CSV 记录 702 项成功、14 项超时、1 项 JVM 堆耗尽，以及 24 项因较小可比实例触及资源上限而跳过的配置。 [并行版运行配置](results/diagnostics/ndd-parallel/optimized-scale-run.json) · [Tic-Tac-Toe 运行配置](results/diagnostics/ndd-parallel/optimized-tic-tac-toe-run.json)

- **NDD-Parallel。** 在 13 个系列的最大配对规模上，6 worker 并行版有 7 个系列用时更短，13 个系列的峰值 RSS 都更低。N-Queens N=13 用时从串行的 16.14 秒降到 6.33 秒（2.55 倍），峰值 RSS 从 2,337 MiB 降到 935 MiB。Tic-Tac-Toe 64 和骑士巡游 9×3 分别加速 1.88 倍和 2.02 倍。Apply OR 64 操作用时从 36.0 毫秒降到 14.0 毫秒，串行和并行的进程总耗时分别为 215 和 214 毫秒。 [对比 CSV](results/comparison.csv) · [并行版验证](results/diagnostics/ndd-parallel/README.md)
- **Picotrav。** 加法器位宽 2,560 时，NDD 仍以 9.49 秒最快，峰值 RSS 为 2,059 MiB。NDD-Parallel 用时 27.57 秒，峰值 RSS 为 502 MiB。与 JDD 的最大共同成功档是 2,048 位。 [Picotrav 数据](results/picotrav/metrics.csv)
- **时间与内存。** 在下表的配对规模上，NDD 在 13 个系列中的 6 个比 JDD 快，JDD 在 13 个系列的峰值 RSS 都更低。NDD 相对 JDD 的最大时间优势见于 Picotrav 和 CNF。Apply、QBF、Hamiltonian Cycle、RelProd 和 McNet 的最大共同档则由 JDD 同时领先时间与内存。 [对比 CSV](results/comparison.csv)
- **Game of Life。** 调度和回收优化让 NDD-Parallel 的 6×4 用时从 14.44 秒降到 11.91 秒，串行 NDD 用时 10.31 秒。4×4 时，记忆化版 Origin 用时是 NDD 的 15.5 倍，并在 5×4 达到 500 秒限时。 [并行版量化诊断](results/diagnostics/ndd-parallel/README.md) · [Origin 量化诊断](results/diagnostics/game-of-life/README.md)

<!-- RELEASE-COMPARISONS:BEGIN -->
每行取 NDD 成功的最大规模。用时和峰值 RSS 排名均以 1 为最佳，只比较该档成功的后端。JDD 和 NDD-Origin 两列按基线值除以 NDD 值，顺序为**时间 / 内存**，大于 1 表示 NDD 用时更少或更省内存。最后一列用 NDD 除以 NDD-Parallel，大于 1 表示并行版用时更少或更省内存。`@` 指两者都成功的最大档与该行最大档不同。`—` 表示没有可比较的成功档位。Game of Life 的 Origin 使用下文说明的量化记忆化变体。

| 任务 | 最大档 | NDD 用时 / RSS | 用时 / RSS 排名 | 最快 / 最省内存 | JDD / NDD | NDD-Origin / NDD | NDD / NDD-Parallel |
| --- | --- | ---: | ---: | --- | ---: | ---: | ---: |
| N-Queens | 13 | 16.1 s / 2,337 MiB | 2/13 · 5/13 | NDD-Parallel / Adiar-BDD | 16× / 0.766× | 5.46× / 2.69× | 2.55× / 2.5× |
| Tic-Tac-Toe | 64 | 10.7 s / 1,476 MiB | 4/13 · 9/13 | JSylvan / Adiar-BDD | 3.78× / 0.383× | 19.3× / 2.79× | 1.88× / 1.73× |
| Game of Life | 6×4 | 10.3 s / 1,247 MiB | 7/8 · 7/8 | Sylvan / Sylvan | 15.6× / 0.229× @ 5×4 | 15.5× / 2.41× @ 4×4 | 0.865× / 1.3× |
| Hamiltonian Cycle | 11×4 | 5.52 s / 1,352 MiB | 10/12 · 11/12 | Sylvan / Adiar-BDD | 0.353× / 0.169× | — | 0.791× / 6.69× |
| Knight's Tour | 9×3 | 17.1 s / 1,611 MiB | 3/13 · 9/13 | NDD-Parallel / Adiar-BDD | 5.62× / 0.218× | 8.54× / 3.69× | 2.02× / 13.3× |
| CNF Compilation | 960 | 10.5 s / 3,091 MiB | 3/12 · 7/12 | Sylvan / Adiar-BDD | 23.1× / 0.81× | 30.2× / 4.46× @ 640 | 0.924× / 2.75× |
| Picotrav | 2560 | 9.49 s / 2,059 MiB | 1/11 · 9/11 | NDD / Adiar-BDD | 24.1× / 0.643× @ 2048 | — | 0.344× / 4.1× |
| QBF | 2048 | 1.68 s / 1,127 MiB | 9/12 · 11/12 | CUDD / Adiar-BDD | 0.241× / 0.139× | — | 0.821× / 7.31× |
| Apply AND | 64-and | 37.1 ms / 92 MiB | 11/12 · 11/12 | JavaBDD-C / Sylvan | 0.0488× / 0.616× | 3,089× / 2.29× @ 56-and | 2.7× / 1.53× |
| Apply OR | 64-or | 36 ms / 93.7 MiB | 11/12 · 11/12 | JavaBDD-C / Sylvan | 0.053× / 0.6× | — | 2.57× / 1.52× |
| RelProd Next | 56-next | 30.2 ms / 96.1 MiB | 11/12 · 11/12 | Sylvan / Sylvan | 0.753× / 0.634× | — | 1.38× / 1.52× |
| RelProd Prev | 56-prev | 30 ms / 95.2 MiB | 12/12 · 11/12 | Sylvan / Sylvan | 0.743× / 0.604× | — | 1.06× / 1.38× |
| McNet | 52 | 4.09 s / 449 MiB | 11/12 · 11/12 | Sylvan / Sylvan | 0.268× / 0.181× | — | 0.757× / 2.35× |

[可下载的比较数据](results/comparison.csv)
<!-- RELEASE-COMPARISONS:END -->

CNF 的 640 变量档中，NDD 和 NDD-Origin 各创建了约 1,542 万个外层节点。NDD-Origin 转成 BDD 后计数，耗时 110.1 秒。NDD 在外层图上直接计数，耗时 0.54 秒。960 变量档中，NDD-Origin 在合取过程中添加边时耗尽 8 GiB JVM 堆。 [CNF 测量](results/cnf/metrics.csv)

Apply OR 的 64 变量档中，NDD 的操作耗时为 36.0 毫秒，进程总耗时为 215 毫秒。JDD 分别为 1.91 和 65.9 毫秒。NDD-Origin 在最小 OR 档完成两个输入的重建后达到进程限时。 [Apply 测量](results/apply/metrics.csv)

## 测量口径

- 同一任务的各后端使用相同输入和变量序，关闭动态重排。各版 NDD 的字段分组和普通 BDD 标签变量序一致。Sylvan、JSylvan 和 NDD-Parallel 各用 6 个 worker，其余用 1 个。
- 容器内存上限为 16 GiB，关闭 swap。NDD 和 NDD-Origin 的 JVM 堆上限为骑士巡游 12 GiB、N-Queens 和 CNF 8 GiB、Tic-Tac-Toe 4 GiB，其余 2 GiB。NDD-Parallel 对原生图内存使用相同额度。其他后端的内存配置在 N-Queens 和 CNF 为 4 GiB，其余为 2 GiB。GNU `time` 记录实际进程峰值 RSS，包含启动、导入及结果核对。
- 每项进程限时 500 秒。达到资源限制时，图中对应点留空，CSV 记录实测状态和日志。随后跳过该后端更大的可比较实例。
- NDD-Parallel 的 N-Queens 使用原生入口，其余任务与 NDD 共享 JNI 适配入口。Tic-Tac-Toe 采用逐步 ITE，以便在各步骤之间回收节点。Tic-Tac-Toe 和 Apply 每 1,024 次调用触发回收，Hamiltonian Cycle、Picotrav 和 McNet 每 4,096 次触发，其余 JNI 任务每 128 次触发。 [回收间隔探针](results/diagnostics/ndd-parallel/README.md)
- N-Queens 包含初始化，原 JavaBDD 和 JSylvan 入口使用进程总耗时。Apply 和 RelProd 分开画纯运算时间和进程总耗时，McNet 包含转移系统构建。
- 发布表中的每个配置保留一次实测。运行环境为 Intel Core i7-14700KF 和 Linux，工具链版本见运行配置。规模结合 NDD 实测耗时和已知答案选择。Apply 和 RelProd 为保留可核对的整数解数，将操作规模限制在几十毫秒量级。QBF 最大档的 NDD 用时为 1.68 秒。结果对应本仓库给出的实例族。 [运行配置](results/run.json) · [尺度清单](suite/release-scales.json) · [校准记录](suite/release-calibration.md)

原始 CSV 每行对应一个任务、实例、后端和测量轮次。`time_sec` 是对比图使用的用时，`wall_sec` 覆盖整个进程，`max_rss_kb` 是以 KiB 计的峰值 RSS。`status` 和 `detail` 说明缺测原因，`stdout` 和 `stderr` 指向单项日志。 [原始 CSV](results/metrics.csv)

## 运行方法

需要 Linux 或 WSL、Docker、Git 和 Bash。初始化固定版本并构建工具链容器，DD-BDD 额外需要安装到 `.build/` 的 .NET 8 SDK。

```sh
git clone --recurse-submodules https://github.com/TelosCheney/NDD-Benchmark.git
cd NDD-Benchmark
docker build -t ndd-benchmark-toolchain:local .
scripts/bootstrap_dotnet
scripts/container python3 scripts/run_benchmarks.py --profile smoke --jobs 6 --output .build/smoke
```

用独立输出目录复跑完整发布矩阵并生成静态图和交互 HTML。

```sh
scripts/container python3 scripts/run_benchmarks.py --profile scale \
  --scale-config suite/release-scales.json --ttt-layout localized --ttt-field-width 8 \
  --cnf-field-width 4 --knights-field-steps 2 --life-projection memoized --sylvan-workers 6 \
  --ndd-parallel-workers 6 --timeout 500 --skip-after-timeout --jobs 6 --output .build/reproduction
scripts/container python3 scripts/publish_scale_results.py .build/reproduction --release
```

跑分逐项执行，每完成一个配置就写入 CSV。`--jobs 6` 控制构建并行度，`--sylvan-workers 6` 和 `--ndd-parallel-workers 6` 分别设置 worker 数。添加 `--targets NDD-Parallel` 可只测并行 NDD。使用 `--benchmark` 和 `--instance` 指定任务和实例。 [数据说明](data/README.md)

```sh
scripts/container benchmarks/nqueens/scripts/run --profile scale --instance 11 12 \
  --targets NDD NDD-Origin JDD --output .build/queens-check
```

`--no-build` 复用已有的原生任务二进制。发布批次的输入随仓提供或离线生成，其他 profile 可用 `scripts/fetch_data.py` 导入数据。

可用 `scripts/container python3 scripts/supplement_node_counts.py --jobs 6` 复现节点补测。脚本读取发布的性能 CSV，把断点和节点表写到 `.build/node-supplement/`。`--targets` 选择后端，`--memory-mib` 设置并行任务的内存调度预算。

## 目录和来源

| 目录 | 内容 |
| --- | --- |
| `benchmarks/` | 各任务实现、样例和入口 |
| `libraries/` | 第三方库固定提交和原 Java/.NET 源码 |
| `backends/` | 原生、Java 和 .NET 适配器 |
| `suite/` | 构建、实例选择和输入生成 |
| `data/` | 外部数据清单和本机数据缓存 |
| `results/` | 发布 CSV、运行配置、日志和图表 |

迁入的工作负载保留许可证和精确版本信息，局部修改随任务源码维护。 [源码来源和许可证](suite/native/README.md)
