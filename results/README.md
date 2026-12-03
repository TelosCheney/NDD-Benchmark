# Benchmark figures

[Interactive explorer](explorer.html) · [Raw measurements](metrics.csv) · [Run configuration](run.json) · [English README](../README.md) · [中文说明](../README.zh-CN.md)

NDD-Parallel uses 6 workers. Runtime is cold process wall time. Each plotted point is the median of successful runs. Peak RSS includes initialization and result validation. The dashed GPU line on both memory figures shows the device reservation in MiB.

The node figures show cumulative creation and end-of-run residency. Dark bars show label BDDs and light bars show outer NDD nodes. GPU labels are inline. The GPU N-Queens 14 creation count sums its 14 partitions and its residency is measured after the last partition.

[Comparison CSV](comparison.csv) · [CPU cache diagnosis](diagnostics/life-cpu-cache/README.md)

[N-Queens](#nqueens) · [Tic-Tac-Toe](#tic-tac-toe) · [Game of Life](#game-of-life)

| Workload | Axis | Instances | NDD at first and last instance |
| --- | --- | --- | --- |
| N-Queens | Board size (N) | 8, 9, 10, 11, 12, 13, 14 | 0.1 s–145 s |
| Tic-Tac-Toe | Unfixed cells / crosses | 54, 56, 58, 60, 62, 64, 64 / 22 X | 0.216 s–103 s |
| Game of Life | Grid dimensions | 4×4, 5×4, 6×4, 7×4 | 1.61 s–18.7 s |

## N-Queens

[Raw measurements](nqueens/metrics.csv)

![N-Queens Runtime](nqueens/figures/nqueens_time_sec.png)

![N-Queens Runtime (log scale)](nqueens/figures/nqueens_time_sec_log.png)

![N-Queens Peak RSS and GPU VRAM](nqueens/figures/nqueens_max_rss_kb.png)

![N-Queens Peak RSS and GPU VRAM (log scale)](nqueens/figures/nqueens_max_rss_kb_log.png)

![N-Queens Nodes created](nqueens/figures/nqueens_nodes_created.png)

![N-Queens Nodes alive](nqueens/figures/nqueens_nodes_alive.png)


## Tic-Tac-Toe

[Raw measurements](tic-tac-toe/metrics.csv)

![Tic-Tac-Toe Runtime](tic-tac-toe/figures/tic-tac-toe_time_sec.png)

![Tic-Tac-Toe Runtime (log scale)](tic-tac-toe/figures/tic-tac-toe_time_sec_log.png)

![Tic-Tac-Toe Peak RSS and GPU VRAM](tic-tac-toe/figures/tic-tac-toe_max_rss_kb.png)

![Tic-Tac-Toe Peak RSS and GPU VRAM (log scale)](tic-tac-toe/figures/tic-tac-toe_max_rss_kb_log.png)

![Tic-Tac-Toe Nodes created](tic-tac-toe/figures/tic-tac-toe_nodes_created.png)

![Tic-Tac-Toe Nodes alive](tic-tac-toe/figures/tic-tac-toe_nodes_alive.png)


## Game of Life

[Raw measurements](game-of-life/metrics.csv)

![Game of Life Runtime](game-of-life/figures/game-of-life_time_sec.png)

![Game of Life Runtime (log scale)](game-of-life/figures/game-of-life_time_sec_log.png)

![Game of Life Peak RSS and GPU VRAM](game-of-life/figures/game-of-life_max_rss_kb.png)

![Game of Life Peak RSS and GPU VRAM (log scale)](game-of-life/figures/game-of-life_max_rss_kb_log.png)

![Game of Life Nodes created](game-of-life/figures/game-of-life_nodes_created.png)

![Game of Life Nodes alive](game-of-life/figures/game-of-life_nodes_alive.png)
