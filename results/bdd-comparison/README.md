# CUDD、Sylvan 与 WarpDD 的固定变量顺序 ROBDD 对照

主矩阵共 141 次冷进程。测试机为 Intel(R) Core(TM) i7-14700KF 和 NVIDIA GeForce RTX 4070。

[时间图](runtime.png) · [内存图](memory.png) · [Apply 冷墙钟图](apply-wall.png) · [逐档统计](summary.csv) · [原始记录](runs.csv) · [版本和配置](run.json)

三个实现均启用补边，固定同一变量顺序。N-Queens 的每行列号固定为四位，MSB 在前。共享上一轮 NDD 的增量式 Row-Star 操作序列，按原约束合法域构造完整解空间。Apply 复用上一轮的确定性交叉基数输入并对相同操作数单独运行 AND 或 OR。

CUDD 使用 1 线程。Sylvan 的 1/6 worker 配对先导为每项负载选一个固定配置，N-Queens 选 6，Apply 选 6。

† 使用更大的 WarpDD 容量配置。共享输入与 WarpDD 算子实现保持一致。 [复测记录](expanded.csv)

‡ 使用本地复测构建，将 WarpDD 的补边句柄从 24 位扩大到 26 位，同时扩大 GPU 容量。布尔算子、变量顺序和输入保持一致。 [扩展句柄复测](wide-ids.csv)

N=15 的 GPU 复测先在 26 位句柄上增大逐层队列，再按需扩大补边句柄和节点容量。§ 标记 27 位或 28 位构建的测量，实际位宽见统计 CSV 中的 profile 列。 [N=15 GPU 复测](queens15-gpu-rechecks.csv)

28 位构建的首次校验在 163.8 秒时停止。后续配置扩大操作缓存，并每 15 条指令执行一次 GC。正式墙钟包含 GC 时间。 [配置和过程状态](queens15-gpu-rechecks.csv)

¶ 标记 Sylvan 的 N=15 复测。Lace 每 worker 的任务队列增至 4,194,304 项，仍使用 6 worker 和 8 GiB 的 Sylvan 库预算。 [构建记录](queens15-sylvan-recheck.json)

## N-Queens（冷墙钟，秒）

| 规模 | CUDD | Sylvan | WarpDD |
| --- | ---: | ---: | ---: |
| 8 | 0.021 | 0.010 | 0.156 |
| 9 | 0.025 | 0.016 | 0.159 |
| 10 | 0.041 | 0.040 | 0.176 |
| 11 | 0.115 | 0.089 | 0.177 |
| 12 | 0.581 | 0.251 | 0.187 |
| 13 | 3.902 | 1.057 | 0.438 † |
| 14 | 21.950 | 5.130 | 1.447 ‡ |
| 15 | 152.808 | 24.665 ¶ | 10.262 § |

## Apply AND（单次 Apply，毫秒）

| 规模 | CUDD | Sylvan | WarpDD |
| --- | ---: | ---: | ---: |
| 80 | 4.624 | 6.060 | 0.977 |
| 144 | 266.751 | 65.514 | 4.498 |
| 224 | 7891.044 | 503.655 | 27.853 |
| 256 | 8789.857 | 1250.571 | 40.283 † |

## Apply OR（单次 Apply，毫秒）

| 规模 | CUDD | Sylvan | WarpDD |
| --- | ---: | ---: | ---: |
| 80 | 5.340 | 5.969 | 1.007 |
| 144 | 252.088 | 55.247 | 4.826 |
| 224 | 7479.011 | 686.874 | 28.716 |
| 256 | 5753.003 | 950.003 | 41.909 † |

## Sylvan worker 先导

| 任务与档位 | 1 worker 中位数 | 6 worker 中位数 |
| --- | ---: | ---: |
| N-Queens 12 | 0.562 s | 0.272 s |
| N-Queens 13 | 3.266 s | 1.012 s |
| Apply 144-and | 279.412 ms | 64.852 ms |
| Apply 144-or | 254.231 ms | 60.250 ms |
| Apply 224-and | 2474.479 ms | 515.284 ms |
| Apply 224-or | 3503.020 ms | 710.009 ms |

## 计时与校验

- 每个单元使用三个独立冷进程，轮换引擎顺序。N-Queens 每次限时 1000 秒，Apply 每次限时 120 秒。CPU 使用同一配置值作为库的内存预算，WarpDD 的设备缓冲区容量及 GC 参数保存在每次命令中。
- N-Queens 冷墙钟覆盖初始化、约束导入、求解和清理。Apply 主图计量导入完成后的单次调用到结果根就绪，包含 WarpDD 提交和同步。Apply 冷墙钟另列。各正式样本的进程峰值 RSS 单独采集，设备分配量包含预留容量。
- 每个引擎与配置用独立校验进程导出最终根。校验包括 Python 整数精确计数，以及与 CUDD 导出根比较。字节序列有差异时，使用一个新的 CUDD 进程求 XOR，要求结果为空。正式计时不含导出和校验。

## 复现

从仓库根目录运行。CPU 构建命令复用现有 CUDD 和 Sylvan 的 Release 静态库与构建清单。WarpDD 构建读取 CUDA 与 NVRTC 头文件，分离工具链可按子模块文档设置对应环境变量。

```sh
python3 experiments/bdd-comparison/build_cpu.py
WARPDD_BUILD_DIR="$PWD/.build/bdd-comparison/warpdd" bash libraries/warpdd-bdd/ndd-gpu/robdd/build.sh
python3 experiments/bdd-comparison/campaign.py
python3 experiments/bdd-comparison/report.py results/bdd-comparison
```
