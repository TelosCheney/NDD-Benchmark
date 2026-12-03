# Game of Life 7×4 CPU cache diagnosis

Both CPU implementations originally timed out at 300 s with a 2 GiB budget. The 7×4 case keeps the original single-bit fields, variable order, descending projection order and unrestricted output states. It has 54 predecessor variables and 28 output variables. The 6×4 case has 48 predecessor variables and 24 output variables.

| Configuration | Budget | Serial NDD | NDD-Parallel, 6 workers |
| --- | ---: | ---: | ---: |
| Original operation caches | 2 GiB | 300 s timeout | 300 s timeout |
| Original operation caches | 8 GiB | 125 s timeout | 125 s timeout |
| Larger operation caches | 2 GiB | 22.487 s | 22.419 s |

The serial cache grew from 131,072 to 2,097,152 entries per operation. The six-worker engine's shared cache grew from 262,144 to 4,194,304 entries. These were the only parameter changes for the two successful 2 GiB pilot runs, and both returned 0. The separate 4 GiB native run also increased its periodic collection interval from 128 to 1,024 and took 24.522 s. The published configuration uses the larger caches and retains the original 2 GiB budget and collection interval throughout the Life series. [Pilot CSV](cache-sweep.csv) · [Published repeats](../../game-of-life/metrics.csv)

A JVM stack captured after 83 s with the original cache and the 8 GiB heap shows the serial process in recursive AND and node-table lookup. The process RSS was about 322 MiB shortly before the capture, and the GC log shows two young collections totaling about 65 ms. The direct-mapped operation cache can overwrite a still-needed subproblem when another pair hashes to the same slot. The cache-only A/B runs show that the cost of revisiting those subproblems dominated the original jump. After tuning, cumulative outer node creation still grows by about 1.9× from 6×4 to 7×4 and quantification accounts for most of the CPU runtime. [Stack](life7-serial-8g.stack) · [Heap-only GC log](life7-serial-8g.gc) · [Larger-cache GC log](life7-serial-cache21.gc)

The native benchmark starts six Lace workers. Its one-bit BDD fast path runs Apply and EXISTS on the caller in this configuration. The `PNDD_TASKS` lines in the published stderr contain zero spawned tasks for Life.

The cache settings are `NDD_BENCH_SERIAL_CACHE_ENTRIES` and `NDD_BENCH_PARALLEL_CACHE_ENTRIES` in the command environment. For the budget-only trials, set `-M 8192` and restore the corresponding original cache size. The headline times are medians of the published cold-process repeats. [Runner](../../../scripts/run_ndd_scaling.py)
