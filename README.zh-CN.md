# NDD Benchmark · 实现扩展性对照

[English](README.md) · [简体中文](README.zh-CN.md)

`ndd-performance` 分支比较串行 NDD、6 worker 的 CPU 并行 NDD 和驻留式 GPU NDD。不同决策图库之间的对照见 [main](https://github.com/TelosCheney/NDD-Benchmark/tree/main)。

**[全部静态图](results/README.md) · [交互图表](results/explorer.html) · [原始测量 CSV](results/metrics.csv) · [运行配置](results/run.json)**

## 参测实现

| 名称 | 实现 |
| --- | --- |
| **NDD** | 串行 Java SoA NDD，1 worker。 [子模块](libraries/ndd) |
| **NDD-Parallel** | 原生 CPU NDD，BDD 标签，固定 6 个 Lace worker。 [子模块](libraries/ndd-parallel) |
| **NDD-GPU** | 驻留式 CUDA NDD，使用内联 bitset 标签和协作调度。 [源码与实验](experiments/ndd-gpu/resident/multiblock/) |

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

扩档沿用 main 的输入生成系列。GPU 在 Apply 和 RelProd 上复用驻留算子，其余六项使用针对输入结构的前沿或分解算法。 [GPU 实现与校验口径](results/diagnostics/extended-scales/README.md) · [较快任务继续扩档](results/diagnostics/upper-scales/README.md)


## 结果和测量口径

每条记录对应一次独立冷进程。墙钟包含进程启动、构图或导入、求解、计数和清理。GPU 按任务选用前期实测表现较好的配置。N-Queens 和井字棋的 CPU、GPU 编码不同，结果反映各自实际配置的整场表现。两张峰值 RSS 图均用同一 MiB 纵轴叠加 GPU 显存预留虚线。 [逐档对比](results/comparison.csv)

| 实例 | 串行 NDD | 六 worker CPU | GPU | 解数 |
| --- | ---: | ---: | ---: | ---: |
| N-Queens 14 | 145.203 s | 44.322 s | 2.703 s | 365,596 |
| Tic-Tac-Toe 64 格，21 个 X | 11.091 s | 6.413 s | 0.552 s | 136,288 |
| Tic-Tac-Toe 64 格，22 个 X | 102.539 s | 36.600 s | 1.823 s | 9,734,400 |
| Game of Life 6×4 | 8.119 s | 10.099 s | 0.393 s | 0 |
| Game of Life 7×4 | 18.654 s | 18.483 s | 0.617 s | 0 |

Life 各配置测三次独立冷进程。扩大 CPU 算子缓存后，两种实现均在原 2 GiB 预算内完成 7×4。NDD-Parallel 仍启动六个 worker，Life 的单比特 Apply 和 EXISTS 快路径在调用线程执行。N-Queens 和原有井字棋档位沿用首轮实测。新增的 22-X 档扩大了管理器预算，每种后端测一次冷进程。 [Life CPU 排查](results/diagnostics/life-cpu-cache/README.md) · [测量来源](results/run.json)

## 运行方法

使用 Linux 或 WSL。初始化子模块，准备 NVIDIA 驱动、含 NVRTC 和设备头文件的 CUDA 工具链、JDK 17、CMake、Ninja 或 Make、C++ 编译器、Bison、Flex、Boost 头文件、GNU time 和 Matplotlib。将 `JAVA_HOME`、`CUDA_PATH` 指向实际安装位置。分开安装 CUDA 组件时，可显式设置 `NDD_CUDA_INCLUDE`、`NDD_CUDA_DEVICE_INCLUDE`、`NDD_NVRTC_INCLUDE` 和 `NDD_GPU_NVRTC`。

```sh
git submodule update --init --recursive
python3 scripts/run_ndd_scaling.py --build --output .build/ndd-scaling/reproduction
python3 scripts/publish_ndd_scaling.py .build/ndd-scaling/reproduction --output .build/ndd-scaling/gallery
```

追加 `--repeats 5` 可重复采样。用 `--benchmark nqueens --instance 8 14` 可单独验证两个规模，用 `--instance 64-X22` 可复测新增井字棋档。已完成构建时，可用 `--prepared .build/ndd-performance` 复用 CPU 构建树和现有 CUDA 镜像。

## 仓库结构

- [suite/ndd_scaling.py](suite/ndd_scaling.py) 保存规模矩阵与后端配置。
- [scripts/run_ndd_scaling.py](scripts/run_ndd_scaling.py) 执行测量。[scripts/publish_ndd_scaling.py](scripts/publish_ndd_scaling.py) 生成图表和离线浏览器。
- [benchmarks/](benchmarks/) 与 [backends/](backends/) 保存共享题目及 CPU 适配器，[experiments/ndd-gpu/](experiments/ndd-gpu/) 保存 CUDA 实现和诊断程序。
- [results/](results/) 保存本分支数据和图表。[GPU 研发诊断](results/diagnostics/ndd-gpu-resident/) 保留配置选择依据。
