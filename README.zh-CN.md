# NDD Benchmark · 实现扩展性对照

[English](README.md) · [简体中文](README.zh-CN.md)

`ndd-performance` 分支在 11 项基准中比较三种 NDD 实现，覆盖从组合搜索到符号模型检验的任务。NDD 将布尔变量划分为字段，每条边的标签表示沿该边转移的字段赋值集合。不同决策图库之间的对比见 [main](https://github.com/TelosCheney/NDD-Benchmark/tree/main)。

**[全部静态图](results/README.md) · [交互图表](results/explorer.html) · [原始测量 CSV](results/metrics.csv) · [运行配置](results/run.json)**

图集提供用时和主机峰值 RSS 的线性图与对数图，内存图叠加 GPU 显存预留曲线。下载 `explorer.html` 后可在浏览器中离线选择实现并查看具体测量值。

GPU 单后端实验将 N-Queens 扩至 N=18，并测出 Game of Life 的显存边界。 [GPU NDD 极限测试](results/README.md#gpu-ndd-scaling-limits)

[参测实现](#参测实现) · [测试项目和输入](#测试项目和输入) · [结果](#结果) · [测量口径](#测量口径) · [局限与后续方向](#局限与后续方向) · [运行方法](#运行方法)

## 参测实现

| 结果中的名称 | 边标签后端 | 实现和接入方式 |
| --- | --- | --- |
| **NDD** | **BDD** | CPU 上的串行 Java NDD，使用结构分离数组（SoA）存储和 1 个 worker。N-Queens 使用库自带的 Java 求解器。 [子模块](libraries/ndd) |
| **NDD-Parallel** | **BDD** | 原生 CPU 并行 NDD，固定 6 个 Lace worker。N-Queens 使用原生求解器，其余任务通过 JNI 调用原生引擎。 [子模块](libraries/ndd-parallel) |
| **NDD-GPU** | **Bitset** | WarpDD 的 CUDA NDD 实现。驻留式引擎用内联位掩码存储标签，并采用协作调度。发布的 GPU 系列也包含针对具体任务的前沿或分解路径。 [固定版本子模块](libraries/warpdd/) · [架构设计](libraries/warpdd/DESIGN_NOTES.md) |

## 测试项目和输入

| 任务 | 规模 | 编码及输入 |
| --- | --- | --- |
| [N-Queens](benchmarks/nqueens/) | N=8–14 | 统计互不攻击的皇后摆法。CPU 使用按行独热编码。GPU 使用紧凑二进制列编码，N=14 按第一行分区。 |
| [Tic-Tac-Toe](benchmarks/tic-tac-toe/) | 21 个 X、54–64 个自由格（步长 2），另加全开放的 22 个 X | 在 4×4×4 棋盘上统计恰有指定数量的 X 且没有同色胜线的终局。各实现使用相同固定格和局部性胜线顺序，GPU 用四位字段，CPU 用八位字段。 |
| [Game of Life](benchmarks/game-of-life/) | 4×4–7×4 | 统计没有前驱的后态。各实现采用一位字段、原变量及量化顺序，无对称性限制。 |
| [Hamiltonian Cycle](benchmarks/hamiltonian-cycle/) | 9×4–13×4 | 统计矩形网格的哈密顿回路。 |
| [Knight's Tour](benchmarks/knights-tour/) | 8×3–10×3 | 统计有方向的开放骑士巡游。 |
| [CNF Compilation](benchmarks/cnf/) | 640–1,600 个变量 | 编译 XOR 递推并统计满足赋值。 |
| [Picotrav](benchmarks/picotrav/) | 1,536–4,096 位加法器 | 检查两份 BLIF 电路是否等价。 |
| [QBF](benchmarks/qbf/) | 1,536–6,144 对变量 | 求解带量词的递推公式。 |
| [Apply](benchmarks/apply/) | 60–224 个变量 | 对生成的 BDD 输入求交与并。 |
| [RelProd](benchmarks/relprod/) | 50–128 位状态 | 计算后继像和前驱像。 |
| [McNet](benchmarks/mcnet/) | 40–80 个开关 | 统计可达状态和死锁。 |

新增的八项任务沿用 `main` 的输入系列。Apply 和 RelProd 使用驻留式 CUDA 算子。Hamiltonian Cycle、Knight's Tour、CNF、Picotrav、QBF 和 McNet 使用针对输入结构的 GPU 路径。 [GPU 实现与校验口径](results/diagnostics/extended-scales/README.md) · [扩档记录](results/diagnostics/upper-scales/README.md)


## 结果

发布结果覆盖 **11 项任务、78 个实例**，共 **514 次成功测量**。下表取各系列三种实现均完成的最大档，列出冷进程墙钟用时，单位为秒。 [逐档对比 CSV](results/comparison.csv)

| 任务 | 最大档 | NDD（秒） | NDD-Parallel（秒） | NDD-GPU（秒） |
| --- | --- | ---: | ---: | ---: |
| N-Queens | 14 | 145.203 | 44.322 | 2.703 |
| Tic-Tac-Toe | 64 格，22 个 X | 102.539 | 36.600 | 1.823 |
| Game of Life | 7×4 | 18.654 | 18.483 | 0.617 |
| Hamiltonian Cycle | 13×4 | 37.065 | 46.148 | 0.153 |
| Knight's Tour | 10×3 | 136.951 | 50.784 | 0.211 |
| CNF Compilation | 1,600 个变量 | 23.715 | 31.670 | 0.156 |
| Picotrav | 4,096 位加法器 | 26.702 | 79.576 | 0.179 |
| QBF | 6,144 对变量 | 18.514 | 23.181 | 0.162 |
| Apply AND | 224 个变量 | 12.084 | 35.793 | 0.959 |
| Apply OR | 224 个变量 | 13.031 | 34.258 | 1.049 |
| RelProd Next | 128 位状态 | 0.410 | 0.659 | 0.601 |
| RelProd Prev | 128 位状态 | 0.389 | 0.611 | 0.604 |
| McNet | 80 个开关 | 26.153 | 40.426 | 0.155 |

- **Tic-Tac-Toe。** 在 64 格全开放的棋盘上，X 从 21 个增加到 22 个后，串行用时从 11.091 秒升至 102.539 秒。22-X 档采用更大的 CPU 管理器预算，解数为 9,734,400。 [井字棋测量](results/tic-tac-toe/metrics.csv) · [运行配置](results/run.json)
- **Game of Life。** 扩大 CPU 算子缓存后，两种实现均在原 2 GiB 预算内完成 7×4。NDD-Parallel 启动 6 个 worker，单比特 Apply 和 EXISTS 快路径由调用线程执行。 [Life CPU 排查](results/diagnostics/life-cpu-cache/README.md)

## 测量口径

- 每个样本使用独立冷进程。墙钟用时覆盖启动、输入解析或重建、初始化、求解、计数与清理。图表采用成功样本的中位数，重复次数随批次和实现而异。测试机使用 Intel Core i7-14700KF 和 NVIDIA GeForce RTX 4070。 [运行配置](results/run.json)
- GNU `time` 记录主机峰值 RSS，单位为 KiB。`device_bytes` 记录任务显式分配的 CUDA 设备内存。每张 RSS 图用同一 MiB 纵轴叠加显存预留虚线，GPU 进程自身的主机 RSS 也在图中保留。 [原始测量](results/metrics.csv) · [内存统计口径](results/diagnostics/extended-scales/README.md)

## 局限与后续方向

当前实验覆盖 CPU 上的 BDD 边标签后端和 GPU 上的 Bitset 边标签后端。N-Queens 和 Tic-Tac-Toe 在 CPU、GPU 上采用不同的字段编码，另有六项任务使用专门的 GPU 算法。因此，用时和内存差异反映标签后端、算法等整套实现的共同影响。GPU 上使用 BDD 边标签的 NDD 仍缺少端到端实测。

后续方向之一是实现并研究 **BDD 标签后端的 NDD 在 GPU 上的表现**。在同一 GPU 上固定输入、字段划分、变量顺序和算子序列，对照 BDD 与 Bitset 后端，可衡量标签表示对性能的影响。CPU 上的 BDD 结果可作为跨设备比较用时与内存的基线。

## 运行方法

使用 Linux 或 WSL。初始化子模块，准备 NVIDIA 驱动、含 NVRTC 和设备头文件的 CUDA 工具链、JDK 17、CMake、Ninja 或 Make、C++ 编译器、Bison、Flex、Boost 头文件、GNU time 和 Matplotlib。将 `JAVA_HOME`、`CUDA_PATH` 指向实际安装位置。分开安装 CUDA 组件时，可显式设置 `NDD_CUDA_INCLUDE`、`NDD_CUDA_DEVICE_INCLUDE`、`NDD_NVRTC_INCLUDE` 和 `NDD_GPU_NVRTC`。

```sh
git clone --branch ndd-performance --recurse-submodules https://github.com/TelosCheney/NDD-Benchmark.git
cd NDD-Benchmark
python3 scripts/run_ndd_scaling.py --build --output .build/ndd-scaling/reproduction
python3 scripts/publish_ndd_scaling.py .build/ndd-scaling/reproduction --output .build/ndd-scaling/gallery
```

追加 `--repeats 5` 可重复采样。用 `--benchmark nqueens --instance 8 14` 可验证两个规模，用 `--benchmark tic-tac-toe --instance 64-X22` 可复测 22-X 档。已有仓库的读者可用 `git submodule update --init --recursive` 初始化子模块。已完成构建时，省略 `--build` 可复用现有 CUDA 构建，并用 `--prepared .build/ndd-performance` 指定 CPU 构建目录。

## 仓库结构

- [suite/ndd_scaling.py](suite/ndd_scaling.py) 保存规模矩阵与后端配置。
- [scripts/run_ndd_scaling.py](scripts/run_ndd_scaling.py) 执行测量。[scripts/publish_ndd_scaling.py](scripts/publish_ndd_scaling.py) 生成图表和离线浏览器。
- [benchmarks/](benchmarks/) 与 [backends/](backends/) 保存共享题目及 CPU 适配器，[libraries/warpdd/](libraries/warpdd/) 固定 WarpDD `ndd` 分支的参测提交。后续 GPU 决策图库研发在 [WarpDD](https://github.com/TelosCheney/WarpDD) 进行。
- [results/](results/) 保存本分支数据和图表。[GPU 研发诊断](results/diagnostics/ndd-gpu-resident/) 保留配置选择依据。
