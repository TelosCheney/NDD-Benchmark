# GPU NDD 四位与八位 Field 对照

在同一块 RTX 4070 上配对运行。保留布尔变量顺序、原始约束和算子序列。八位组把相邻两个四位 Field 合并。N-Queens 每个四位 Field 存一行的列号，八位版本每个 Field 存相邻两行，N=15 末尾空余四位从计数域中排除。

两组采用相同的队列、节点容量和近似相同的边区与临时工作区字节预算。当前四位与八位实现的边记录分别占 8 和 40 字节。显存列给出设备缓冲区分配量，每组跑三个独立进程，完成样本取中位数。N-Queens 单次限时 1000 秒，Apply 限时 120 秒。

[图表](comparison.png) · [统计数据](summary.csv) · [配对逐次记录](runs.csv) · [八位扩容记录](expanded-eight-bit.csv)

| 实例 | Field 位宽 | 完成次数 | 墙钟 s | Apply ms | 显存分配 MiB | 状态 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| queens-14-incremental | 4 | 3/3 | 1.170 | 193.671 | 2624.3 | ok |
| queens-14-incremental | 8 | 0/3 | — | — | 2624.1 | edges/pending at step 10, field 3 |
| queens-15-incremental | 4 | 3/3 | 3.528 | 1167.090 | 5568.4 | ok |
| queens-15-incremental | 8 | 0/3 | — | — | 5568.2 | edges/pending at step 9, field 4 |
| apply-80-and | 4 | 3/3 | 0.168 | 1.303 | 326.3 | ok |
| apply-80-and | 8 | 3/3 | 0.176 | 7.252 | 326.2 | ok |
| apply-80-or | 4 | 3/3 | 0.170 | 1.619 | 326.3 | ok |
| apply-80-or | 8 | 3/3 | 0.186 | 9.617 | 326.2 | ok |
| apply-144-and | 4 | 3/3 | 0.227 | 5.421 | 642.6 | ok |
| apply-144-and | 8 | 3/3 | 0.298 | 36.904 | 642.3 | ok |
| apply-144-or | 4 | 3/3 | 0.202 | 6.188 | 642.6 | ok |
| apply-144-or | 8 | 3/3 | 0.298 | 43.238 | 642.3 | ok |
| apply-224-and | 4 | 3/3 | 0.352 | 27.982 | 1274.9 | ok |
| apply-224-and | 8 | 0/3 | — | — | 1274.4 | edges/pending at step 0, field 14 |
| apply-224-or | 4 | 3/3 | 0.506 | 32.215 | 1274.9 | ok |
| apply-224-or | 8 | 0/3 | — | — | 1274.4 | edges/pending at step 0, field 14 |
| apply-256-and | 4 | 3/3 | 0.459 | 50.616 | 1275.0 | ok |
| apply-256-and | 8 | 0/3 | — | — | 1274.5 | edges/pending at step 0, field 13 |
| apply-256-or | 4 | 3/3 | 0.495 | 57.410 | 1275.0 | ok |
| apply-256-or | 8 | 0/3 | — | — | 1274.5 | edges/pending at step 0, field 13 |

## 八位扩容复测

| 实例 | 完成次数 | 墙钟 s | Apply ms | 显存分配 MiB | 状态 |
| --- | ---: | ---: | ---: | ---: | --- |
| queens-14-incremental | 3/3 | 3.265 | 349.052 | 10400.140 | ok |
| queens-15-incremental | 0/1 | — | — | — | edges/pending at step 13, field 3 |
| apply-224-and | 3/3 | 0.807 | 170.677 | 5401.772 | ok |
| apply-224-or | 3/3 | 0.842 | 211.912 | 5404.399 | ok |
| apply-256-and | 3/3 | 1.119 | 294.444 | 5422.166 | ok |
| apply-256-or | 3/3 | 1.208 | 382.363 | 5426.489 | ok |
| queens-15-incremental，重新分配边区并内联计数 | 3/3 | 9.970 | 1789.320 | 11008.2 | 2,279,184 解 |

N=16 额外复测保留四位编码和完整棋盘。增量式每步检查 GC 的配置达到第 12 步后触及队列上限，结束墙钟为 238.78 秒。平衡合取也触及分块队列容量。 [增量式日志](n16/run.err) · [平衡合取日志](n16/balanced.err)
