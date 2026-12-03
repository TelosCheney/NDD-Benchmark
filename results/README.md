# Benchmark figures

[Interactive explorer](explorer.html) · [Raw measurements](metrics.csv) · [Run configuration](run.json) · [English README](../README.md) · [中文说明](../README.zh-CN.md)

NDD-Parallel uses 6 workers. Runtime is cold process wall time. Each plotted point is the median of successful runs. Peak RSS includes initialization and result validation. The dashed GPU line on both memory figures shows the device reservation in MiB.

A gap means that no successful sample was available. The CSV preserves the result and status of each attempt. Each task has four figures using the shared publication style.

[Comparison CSV](comparison.csv) · [CPU cache diagnosis](diagnostics/life-cpu-cache/README.md) · [Extended workloads](diagnostics/extended-scales/README.md) · [Upper-scale campaign](diagnostics/upper-scales/README.md)

[GPU-only scaling limits for N-Queens and Game of Life](#gpu-ndd-scaling-limits)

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

## GPU NDD scaling limits

[GPU-only raw attempts](gpu-limits/metrics.csv) · [GPU-only run configuration](gpu-limits/run.json)

This experiment measures the CUDA Bitset NDD alone. N-Queens increases the board size by one from 8. Game of Life increases the height by one from 4×4 with the width fixed at four, an unconstrained one-cell predecessor border, and no symmetry restriction. The standard campaign uses a 500-second cutoff. The N=18 follow-up allows the same CUDA configuration to run to completion.

The RTX 4070 has 12,282 MiB of VRAM, with 11,090 MiB available to CUDA before each attempt.

| Workload | Largest completed size | Cold wall time | Peak host RSS | GPU reservation | Boundary or follow-up |
| --- | --- | ---: | ---: | ---: | --- |
| N-Queens | 18 | 1,085.151 s | 127.8 MiB | 3,744.0 MiB | 18 completed with the cutoff disabled |
| Game of Life | 10×4 | 8.116 s | 118.9 MiB | 10,429.5 MiB | 11×4, the expanded arena exceeded VRAM |

### N-Queens

Each field represents the column occupied by one queen. The column code widens from three to four bits at N=9 and from four to five bits at N=17. From N=14, the solver partitions on legal prefixes and reuses the device allocations across partitions. A left-half first-row partition contributes twice its count by reflection. On odd boards, center-column partitions contribute their count once. One compound NDD input per pivot row encodes its constraints with later rows. N=17 completed 1,473 partitions and returned 95,815,104 placements. Every completed size matches the reference count. [OEIS A000170](https://oeis.org/A000170)

At N=18, the three-row partition hit its configured node capacity. The four-row run initially reached the 500-second cutoff, with 9,024 of 18,132 prefixes at its last checkpoint. With the cutoff disabled, the same executable and arena completed all 18,132 prefixes and counted **666,090,624** placements. The smaller reservation at N=18 reflects the deeper partitioning. [Completed run log](gpu-limits/logs/nqueens/18/stars-4-uncapped.err)

![N-Queens GPU-only runtime](gpu-limits/nqueens/time_sec.png)

![N-Queens GPU-only runtime (log scale)](gpu-limits/nqueens/time_sec_log.png)

![N-Queens GPU-only peak RSS and GPU VRAM](gpu-limits/nqueens/max_rss_kb.png)

![N-Queens GPU-only peak RSS and GPU VRAM (log scale)](gpu-limits/nqueens/max_rss_kb_log.png)

### Game of Life

The workload builds the transition relation, existentially removes the predecessor variables and counts the complement on the output grid. A compact binary node keeps the two targets, edge masks and field index. It can report zero directly when the final canonical root is false, with an exact wide count available for a nonempty root. All completed sizes returned zero. The chunked queue allocates storage to fields as they receive pairs. Packing the masks and references into the same pending record cuts its size from 16 to 8 bytes. At 10×4, the periodic-collection configuration took 133.915 s. The final configuration with a larger arena, packed records and fewer queue lookups took 8.116 s.

At 11×4, a shared queue ran out of space after the process had reserved 11,018.4 MiB. Collection, forward projection and row-by-row projection also encountered arena capacity limits. The expanded profile required 12,397.6 MiB, so the runner stopped before GPU allocation. These limits apply to the tested resident implementations and arena settings. [Raw attempts](gpu-limits/metrics.csv)

![Game of Life GPU-only runtime](gpu-limits/game-of-life/time_sec.png)

![Game of Life GPU-only runtime (log scale)](gpu-limits/game-of-life/time_sec_log.png)

![Game of Life GPU-only peak RSS and GPU VRAM](gpu-limits/game-of-life/max_rss_kb.png)

![Game of Life GPU-only peak RSS and GPU VRAM (log scale)](gpu-limits/game-of-life/max_rss_kb_log.png)

### Measurement protocol

- Each plotted timing represents one fresh CUDA process for the selected configuration. Wall time includes initialization, all partitions or Life operations, result checking and teardown. The standard 500-second watchdog covers a whole attempt. The figure uses the completed N=18 follow-up, and the raw CSV retains the capped attempt.
- Host peak RSS comes from Linux `wait4` resource usage. The dashed line gives explicit CUDA buffer reservation in MiB. The run records free and total VRAM reported by the CUDA driver before allocation. Reserved memory includes spare arena capacity.
- The × on the Life memory plot gives the requested reservation that the GPU could not satisfy. The CSV preserves arena failures, attempted reservations, time limits and retry configurations. Arena failures identify the capacity or allocation that blocked each configuration.

### Reproduce the GPU-only campaign

Run these commands from the repository root with the CUDA build prerequisites. [Top-level README](../README.md#reproduce)

```sh
python3 scripts/run_ndd_scaling.py --build --targets NDD-GPU --benchmark nqueens --instance 8 \
  --output .build/ndd-gpu-limits/build-smoke
python3 scripts/run_ndd_gpu_limits.py --output .build/ndd-gpu-limits/reproduction
python3 scripts/run_ndd_gpu_limits.py --benchmark nqueens --size 18 --timeout 0 \
  --output .build/ndd-gpu-limits/reproduction-n18
```

Use `--benchmark` and `--size` to select a workload and board size. `--plan` selects arena and encoding configurations. `--figures-only` regenerates plots from an existing measurement directory. [Published test configurations](../suite/ndd-gpu-limit-configs.json)
