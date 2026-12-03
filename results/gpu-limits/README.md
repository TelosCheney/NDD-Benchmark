# GPU NDD scaling limits

[All benchmark figures](../README.md) · [Raw attempts](metrics.csv) · [Run configuration](run.json)

This experiment measures the CUDA Bitset NDD alone. N-Queens increases the board size by one from 8. Game of Life increases the height by one from 4×4 with the width fixed at four, an unconstrained one-cell predecessor border, and no symmetry restriction. These are separate series from the three-implementation comparison.

The RTX 4070 has 12,282 MiB of VRAM, with 11,090 MiB available to CUDA before each attempt.

| Workload | Largest completed size | Cold wall time | Peak host RSS | GPU reservation | First unsuccessful size |
| --- | --- | ---: | ---: | ---: | --- |
| N-Queens | 17 | 147.931 s | 118.7 MiB | 7,672.0 MiB | 18, timed out at 500 s |
| Game of Life | 10×4 | 8.116 s | 118.9 MiB | 10,429.5 MiB | 11×4, the expanded arena exceeded VRAM |

## N-Queens

[Runtime](nqueens/time_sec.png) · [Runtime (log scale)](nqueens/time_sec_log.png) · [Peak RSS and GPU VRAM](nqueens/max_rss_kb.png) · [Peak RSS and GPU VRAM (log scale)](nqueens/max_rss_kb_log.png)

Each field represents the column occupied by one queen. The column code widens from three to four bits at N=9 and from four to five bits at N=17. From N=14, the solver partitions on legal prefixes and reuses the device allocations across partitions. A left-half first-row partition contributes twice its count by reflection. On odd boards, center-column partitions contribute their count once. One compound NDD input per pivot row encodes its constraints with later rows. N=17 completed 1,473 partitions and returned 95,815,104 placements. Every completed size matches the reference count. [OEIS A000170](https://oeis.org/A000170)

At N=18, the three-row partition hit its configured node capacity. The four-row retry stayed within the device budget. Its last checkpoint at the 500-second cutoff recorded 9,024 of 18,132 prefixes. The smaller reservations at N=14 and in the N=18 retry reflect the partitioned arena sizes.

## Game of Life

[Runtime](game-of-life/time_sec.png) · [Runtime (log scale)](game-of-life/time_sec_log.png) · [Peak RSS and GPU VRAM](game-of-life/max_rss_kb.png) · [Peak RSS and GPU VRAM (log scale)](game-of-life/max_rss_kb_log.png)

The workload builds the transition relation, existentially removes the predecessor variables and counts the complement on the output grid. A compact binary node keeps the two targets, edge masks and field index. It can report zero directly when the final canonical root is false, with an exact wide count available for a nonempty root. All completed sizes returned zero. The chunked queue allocates storage to fields as they receive pairs. Packing the masks and references into the same pending record cuts its size from 16 to 8 bytes. At 10×4, the periodic-collection configuration took 133.915 s. The final configuration with a larger arena, packed records and fewer queue lookups took 8.116 s.

At 11×4, a shared queue ran out of space after the process had reserved 11,018.4 MiB. Collection, forward projection and row-by-row projection also encountered arena capacity limits. The expanded profile required 12,397.6 MiB, so the runner stopped before GPU allocation. These limits apply to the tested resident implementations and arena settings. [Raw attempts](metrics.csv)

## Measurement protocol

- Each plotted timing represents one fresh CUDA process for the selected configuration. Wall time includes initialization, all partitions or Life operations, result checking and teardown. A watchdog caps a whole attempt at 500 seconds. An × at the time limit marks a censored sample.
- Host peak RSS comes from Linux `wait4` resource usage. The dashed line gives explicit CUDA buffer reservation in MiB. The run records free and total VRAM reported by the CUDA driver before allocation. Reserved memory includes spare arena capacity.
- The × on the Life memory plot gives the requested reservation that the GPU could not satisfy. The CSV preserves arena failures, attempted reservations, time limits and retry configurations. Arena failures identify the capacity or allocation that blocked each configuration.

## Reproduce

Run these commands from the repository root with the CUDA build prerequisites. [Top-level README](../../README.md#reproduce)

```sh
bash experiments/ndd-gpu/resident/multiblock/build.sh
python3 scripts/run_ndd_gpu_limits.py --output .build/ndd-gpu-limits/reproduction
```

Use `--benchmark` and `--size` to select a workload and board size. `--plan` selects arena and encoding configurations. `--figures-only` regenerates plots from an existing measurement directory. [Published test configurations](../../suite/ndd-gpu-limit-configs.json)
