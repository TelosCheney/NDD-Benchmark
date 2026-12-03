# Benchmark figures

[Interactive explorer](explorer.html) · [Raw measurements](metrics.csv) · [Run configuration](run.json) · [English README](../README.md) · [中文说明](../README.zh-CN.md)

NDD-Parallel uses 6 workers. Runtime is cold process wall time. Each plotted point is the median of successful runs. Peak RSS includes initialization and result validation. The dashed GPU line on both memory figures shows the device reservation in MiB.

A gap means that no successful sample was available. The CSV preserves the result and status of each attempt. Each task has four figures using the shared publication style.

[Comparison CSV](comparison.csv) · [CPU cache diagnosis](diagnostics/life-cpu-cache/README.md) · [Extended workloads](diagnostics/extended-scales/README.md) · [Upper-scale campaign](diagnostics/upper-scales/README.md)

[GPU-only scaling limits for N-Queens and Game of Life](gpu-limits/README.md)

[N-Queens](#n-queens) · [Tic-Tac-Toe](#tic-tac-toe) · [Game of Life](#game-of-life) · [Hamiltonian Cycle](#hamiltonian-cycle) · [Knight's Tour](#knights-tour) · [CNF Compilation](#cnf-compilation) · [Picotrav](#picotrav) · [QBF](#qbf) · [Apply](#apply) · [RelProd](#relprod) · [McNet](#mcnet)

| Workload | Axis | Instances | NDD at first and last instance |
| --- | --- | --- | --- |
| N-Queens | Board size (N) | 8, 9, 10, 11, 12, 13, 14 | 0.1 s–145 s |
| Tic-Tac-Toe | Unfixed cells / crosses | 54, 56, 58, 60, 62, 64, 64 / 22 X | 0.216 s–103 s |
| Game of Life | Grid dimensions | 4×4, 5×4, 6×4, 7×4 | 1.61 s–18.7 s |
| Hamiltonian Cycle | Grid dimensions | 9×4, 10×4, 11×4, 12×4, 13×4 | 1.51 s–37.1 s |
| Knight's Tour | Grid dimensions | 8×3, 9×3, 10×3 | 3.28 s–137 s |
| CNF Compilation | Variables | 640, 960, 1280, 1600 | 7.4 s–23.7 s |
| Picotrav | Adder width (bits) | 1536, 2560, 3072, 4096 | 3.32 s–26.7 s |
| QBF | Variable pairs | 1536, 2048, 3072, 4096, 5120, 6144 | 1.04 s–18.5 s |
| Apply | Variables | AND 60, 64, 68, 72, 80, 112, 144, 192, 224 / OR 60, 64, 68, 72, 80, 112, 144, 192, 224 | AND 0.142 s–12.1 s / OR 0.153 s–13 s |
| RelProd | State width (bits) | Next 50, 56, 60, 62, 80, 104, 128 / Prev 50, 56, 60, 62, 80, 104, 128 | Next 0.088 s–0.41 s / Prev 0.0874 s–0.389 s |
| McNet | Independent switches | 40, 52, 56, 60, 72, 80 | 1.36 s–26.2 s |

## N-Queens

[Raw measurements](nqueens/metrics.csv)

![N-Queens Runtime](nqueens/figures/nqueens_time_sec.png)

![N-Queens Runtime (log scale)](nqueens/figures/nqueens_time_sec_log.png)

![N-Queens Peak RSS and GPU VRAM](nqueens/figures/nqueens_max_rss_kb.png)

![N-Queens Peak RSS and GPU VRAM (log scale)](nqueens/figures/nqueens_max_rss_kb_log.png)


## Tic-Tac-Toe

[Raw measurements](tic-tac-toe/metrics.csv)

![Tic-Tac-Toe Runtime](tic-tac-toe/figures/tic-tac-toe_time_sec.png)

![Tic-Tac-Toe Runtime (log scale)](tic-tac-toe/figures/tic-tac-toe_time_sec_log.png)

![Tic-Tac-Toe Peak RSS and GPU VRAM](tic-tac-toe/figures/tic-tac-toe_max_rss_kb.png)

![Tic-Tac-Toe Peak RSS and GPU VRAM (log scale)](tic-tac-toe/figures/tic-tac-toe_max_rss_kb_log.png)


## Game of Life

[Raw measurements](game-of-life/metrics.csv)

![Game of Life Runtime](game-of-life/figures/game-of-life_time_sec.png)

![Game of Life Runtime (log scale)](game-of-life/figures/game-of-life_time_sec_log.png)

![Game of Life Peak RSS and GPU VRAM](game-of-life/figures/game-of-life_max_rss_kb.png)

![Game of Life Peak RSS and GPU VRAM (log scale)](game-of-life/figures/game-of-life_max_rss_kb_log.png)


## Hamiltonian Cycle

[Raw measurements](hamiltonian-cycle/metrics.csv)

![Hamiltonian Cycle Runtime](hamiltonian-cycle/figures/hamiltonian-cycle_time_sec.png)

![Hamiltonian Cycle Runtime (log scale)](hamiltonian-cycle/figures/hamiltonian-cycle_time_sec_log.png)

![Hamiltonian Cycle Peak RSS and GPU VRAM](hamiltonian-cycle/figures/hamiltonian-cycle_max_rss_kb.png)

![Hamiltonian Cycle Peak RSS and GPU VRAM (log scale)](hamiltonian-cycle/figures/hamiltonian-cycle_max_rss_kb_log.png)


## Knight's Tour

[Raw measurements](knights-tour/metrics.csv)

![Knight's Tour Runtime](knights-tour/figures/knights-tour_time_sec.png)

![Knight's Tour Runtime (log scale)](knights-tour/figures/knights-tour_time_sec_log.png)

![Knight's Tour Peak RSS and GPU VRAM](knights-tour/figures/knights-tour_max_rss_kb.png)

![Knight's Tour Peak RSS and GPU VRAM (log scale)](knights-tour/figures/knights-tour_max_rss_kb_log.png)


## CNF Compilation

[Raw measurements](cnf/metrics.csv)

![CNF Compilation Runtime](cnf/figures/cnf_time_sec.png)

![CNF Compilation Runtime (log scale)](cnf/figures/cnf_time_sec_log.png)

![CNF Compilation Peak RSS and GPU VRAM](cnf/figures/cnf_max_rss_kb.png)

![CNF Compilation Peak RSS and GPU VRAM (log scale)](cnf/figures/cnf_max_rss_kb_log.png)


## Picotrav

[Raw measurements](picotrav/metrics.csv)

![Picotrav Runtime](picotrav/figures/picotrav_time_sec.png)

![Picotrav Runtime (log scale)](picotrav/figures/picotrav_time_sec_log.png)

![Picotrav Peak RSS and GPU VRAM](picotrav/figures/picotrav_max_rss_kb.png)

![Picotrav Peak RSS and GPU VRAM (log scale)](picotrav/figures/picotrav_max_rss_kb_log.png)


## QBF

[Raw measurements](qbf/metrics.csv)

![QBF Runtime](qbf/figures/qbf_time_sec.png)

![QBF Runtime (log scale)](qbf/figures/qbf_time_sec_log.png)

![QBF Peak RSS and GPU VRAM](qbf/figures/qbf_max_rss_kb.png)

![QBF Peak RSS and GPU VRAM (log scale)](qbf/figures/qbf_max_rss_kb_log.png)


## Apply

[Raw measurements](apply/metrics.csv)

![Apply Runtime](apply/figures/apply_time_sec.png)

![Apply Runtime (log scale)](apply/figures/apply_time_sec_log.png)

![Apply Peak RSS and GPU VRAM](apply/figures/apply_max_rss_kb.png)

![Apply Peak RSS and GPU VRAM (log scale)](apply/figures/apply_max_rss_kb_log.png)


## RelProd

[Raw measurements](relprod/metrics.csv)

![RelProd Runtime](relprod/figures/relprod_time_sec.png)

![RelProd Runtime (log scale)](relprod/figures/relprod_time_sec_log.png)

![RelProd Peak RSS and GPU VRAM](relprod/figures/relprod_max_rss_kb.png)

![RelProd Peak RSS and GPU VRAM (log scale)](relprod/figures/relprod_max_rss_kb_log.png)


## McNet

[Raw measurements](mcnet/metrics.csv)

![McNet Runtime](mcnet/figures/mcnet_time_sec.png)

![McNet Runtime (log scale)](mcnet/figures/mcnet_time_sec_log.png)

![McNet Peak RSS and GPU VRAM](mcnet/figures/mcnet_max_rss_kb.png)

![McNet Peak RSS and GPU VRAM (log scale)](mcnet/figures/mcnet_max_rss_kb_log.png)
