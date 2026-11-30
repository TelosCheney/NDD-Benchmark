# Benchmark figures

[Raw measurements](metrics.csv) · [Run configuration](run.json) · [English README](../README.md) · [中文说明](../README.zh-CN.md)

11 workloads and 12 implementations. Sylvan and JSylvan use 6 workers.

Runtime uses the workload timer, with process wall time used for the original JavaBDD and JSylvan N-Queens entry points. Apply and RelProd also show process wall time. Peak RSS includes startup, reconstruction and result validation. A gap means the implementation reached a resource limit or that the paired point was skipped.

Each workload has six core figures. Apply and RelProd also plot process wall time. Node charts compare cumulative creation counts and nodes still resident in the manager at the end. Solid segments show BDD nodes, including labels in NDD. Lighter segments show outer NDD nodes. Hatching marks a partial count. Blank node slots include successful runs whose backends did not report that counter.

[Game of Life quantification](diagnostics/game-of-life/README.md) · [JavaBDD-C variable capacity](diagnostics/javabdd-c/README.md) · [DD-BDD count cache](diagnostics/dd-bdd/README.md) · [Hamiltonian Cycle model counts](diagnostics/hamiltonian-cycle/README.md)

[N-Queens](#n-queens) · [Tic-Tac-Toe](#tic-tac-toe) · [Game of Life](#game-of-life) · [Hamiltonian Cycle](#hamiltonian-cycle) · [Knight's Tour](#knights-tour) · [CNF Compilation](#cnf-compilation) · [Picotrav](#picotrav) · [QBF](#qbf) · [Apply](#apply) · [RelProd](#relprod) · [McNet](#mcnet)

| Workload | Axis | Instances | NDD at first and last instance |
| --- | --- | --- | --- |
| N-Queens | Board size (N) | 8, 9, 10, 11, 12, 13 | 0.025–16.1 s |
| Tic-Tac-Toe | Unfixed cells | 54, 56, 58, 60, 62, 64 | 0.175–10.7 s |
| Game of Life | Grid dimensions | 4×3, 4×4, 5×4, 6×4 | 0.125–10.3 s |
| Hamiltonian Cycle | Grid dimensions | 6×4, 8×4, 9×4, 10×4, 11×4 | 0.0957–5.52 s |
| Knight's Tour | Grid dimensions | 7×3, 8×3, 9×3 | 0.451–17.1 s |
| CNF Compilation | Variables | 48, 96, 192, 384, 640, 960 | 0.229–10.5 s |
| Picotrav | Adder width (bits) | 256, 512, 1023, 1536, 2048, 2560 | 0.119–9.49 s |
| QBF | Variable pairs | 512, 1023, 1536, 2048 | 0.173–1.68 s |
| Apply | Variables | AND 56, 60, 64 / OR 56, 60, 64 | AND 0.0206–0.0371 s / OR 0.0216–0.036 s |
| RelProd | State width (bits) | Next 44, 50, 56 / Prev 44, 50, 56 | Next 0.0156–0.0302 s / Prev 0.0178–0.03 s |
| McNet | Independent switches | 20, 24, 30, 40, 52 | 0.121–4.09 s |

## N-Queens

[Raw measurements](nqueens/metrics.csv)

The original JavaBDD and JSylvan entry points use the CSV's `nodes_alive` field for the final result diagram size. Their manager-resident counts are unavailable in this run. The historical NDD entry points sample residency after their final garbage collection.

**Cumulative nodes created.** No counter from JavaBDD-C, DD-BDD, CUDD, Sylvan, OxiDD-BDD, Adiar-BDD.

**Manager-resident nodes at end.** No counter from JDD, JavaBDD, JSylvan, Sylvan, Adiar-BDD.

![N-Queens Runtime](nqueens/figures/nqueens_time_sec.png)

![N-Queens Runtime (log scale)](nqueens/figures/nqueens_time_sec_log.png)

![N-Queens Peak RSS](nqueens/figures/nqueens_max_rss_kb.png)

![N-Queens Peak RSS (log scale)](nqueens/figures/nqueens_max_rss_kb_log.png)

![N-Queens Nodes created](nqueens/figures/nqueens_nodes_created.png)

![N-Queens Nodes alive](nqueens/figures/nqueens_nodes_alive.png)


## Tic-Tac-Toe

[Raw measurements](tic-tac-toe/metrics.csv)

**Cumulative nodes created.** No counter from JavaBDD, JavaBDD-C, JSylvan, DD-BDD, CUDD, Sylvan, OxiDD-BDD, Adiar-BDD.

**Manager-resident nodes at end.** No counter from JDD, JSylvan, Sylvan, Adiar-BDD. Partial counts from NDD-Origin.

![Tic-Tac-Toe Runtime](tic-tac-toe/figures/tic-tac-toe_time_sec.png)

![Tic-Tac-Toe Runtime (log scale)](tic-tac-toe/figures/tic-tac-toe_time_sec_log.png)

![Tic-Tac-Toe Peak RSS](tic-tac-toe/figures/tic-tac-toe_max_rss_kb.png)

![Tic-Tac-Toe Peak RSS (log scale)](tic-tac-toe/figures/tic-tac-toe_max_rss_kb_log.png)

![Tic-Tac-Toe Nodes created](tic-tac-toe/figures/tic-tac-toe_nodes_created.png)

![Tic-Tac-Toe Nodes alive](tic-tac-toe/figures/tic-tac-toe_nodes_alive.png)


## Game of Life

[Raw measurements](game-of-life/metrics.csv)

The NDD series both use per-field existential quantification with per-call memoization. NDD-Origin uses the benchmark patch documented in the quantification diagnostic.

Missing points

- 5x4 · NDD-Origin (timeout)
- 6x4 · NDD-Origin (skipped), JDD (timeout), JavaBDD (timeout), JavaBDD-C (timeout), DD-BDD (timeout)

**Cumulative nodes created.** No counter from JavaBDD, JavaBDD-C, JSylvan, DD-BDD, CUDD, Sylvan, OxiDD-BDD, Adiar-BDD.

**Manager-resident nodes at end.** No counter from JDD, JSylvan, Sylvan, Adiar-BDD. Partial counts from NDD-Origin.

![Game of Life Runtime](game-of-life/figures/game-of-life_time_sec.png)

![Game of Life Runtime (log scale)](game-of-life/figures/game-of-life_time_sec_log.png)

![Game of Life Peak RSS](game-of-life/figures/game-of-life_max_rss_kb.png)

![Game of Life Peak RSS (log scale)](game-of-life/figures/game-of-life_max_rss_kb_log.png)

![Game of Life Nodes created](game-of-life/figures/game-of-life_nodes_created.png)

![Game of Life Nodes alive](game-of-life/figures/game-of-life_nodes_alive.png)


## Hamiltonian Cycle

[Raw measurements](hamiltonian-cycle/metrics.csv)

Missing points

- 6x4 · NDD-Origin (timeout)
- 8x4 · NDD-Origin (skipped)
- 9x4 · NDD-Origin (skipped)
- 10x4 · NDD-Origin (skipped)
- 11x4 · NDD-Origin (skipped)

**Cumulative nodes created.** No counter from JavaBDD, JavaBDD-C, JSylvan, DD-BDD, CUDD, Sylvan, OxiDD-BDD, Adiar-BDD.

**Manager-resident nodes at end.** No counter from JDD, JSylvan, Sylvan, Adiar-BDD.

![Hamiltonian Cycle Runtime](hamiltonian-cycle/figures/hamiltonian-cycle_time_sec.png)

![Hamiltonian Cycle Runtime (log scale)](hamiltonian-cycle/figures/hamiltonian-cycle_time_sec_log.png)

![Hamiltonian Cycle Peak RSS](hamiltonian-cycle/figures/hamiltonian-cycle_max_rss_kb.png)

![Hamiltonian Cycle Peak RSS (log scale)](hamiltonian-cycle/figures/hamiltonian-cycle_max_rss_kb_log.png)

![Hamiltonian Cycle Nodes created](hamiltonian-cycle/figures/hamiltonian-cycle_nodes_created.png)

![Hamiltonian Cycle Nodes alive](hamiltonian-cycle/figures/hamiltonian-cycle_nodes_alive.png)


## Knight's Tour

[Raw measurements](knights-tour/metrics.csv)

**Cumulative nodes created.** No counter from JavaBDD, JavaBDD-C, JSylvan, DD-BDD, CUDD, Sylvan, OxiDD-BDD, Adiar-BDD.

**Manager-resident nodes at end.** No counter from JDD, JSylvan, Sylvan, Adiar-BDD. Partial counts from NDD-Origin.

![Knight's Tour Runtime](knights-tour/figures/knights-tour_time_sec.png)

![Knight's Tour Runtime (log scale)](knights-tour/figures/knights-tour_time_sec_log.png)

![Knight's Tour Peak RSS](knights-tour/figures/knights-tour_max_rss_kb.png)

![Knight's Tour Peak RSS (log scale)](knights-tour/figures/knights-tour_max_rss_kb_log.png)

![Knight's Tour Nodes created](knights-tour/figures/knights-tour_nodes_created.png)

![Knight's Tour Nodes alive](knights-tour/figures/knights-tour_nodes_alive.png)


## CNF Compilation

[Raw measurements](cnf/metrics.csv)

Missing points

- 960 · NDD-Origin (oom)

**Cumulative nodes created.** No counter from JavaBDD, JavaBDD-C, JSylvan, DD-BDD, CUDD, Sylvan, OxiDD-BDD, Adiar-BDD.

**Manager-resident nodes at end.** No counter from JDD, JSylvan, Sylvan, Adiar-BDD. Partial counts from NDD-Origin.

![CNF Compilation Runtime](cnf/figures/cnf_time_sec.png)

![CNF Compilation Runtime (log scale)](cnf/figures/cnf_time_sec_log.png)

![CNF Compilation Peak RSS](cnf/figures/cnf_max_rss_kb.png)

![CNF Compilation Peak RSS (log scale)](cnf/figures/cnf_max_rss_kb_log.png)

![CNF Compilation Nodes created](cnf/figures/cnf_nodes_created.png)

![CNF Compilation Nodes alive](cnf/figures/cnf_nodes_alive.png)


## Picotrav

[Raw measurements](picotrav/metrics.csv)

Missing points

- 256 · NDD-Origin (timeout)
- 512 · NDD-Origin (skipped)
- 1023 · NDD-Origin (skipped)
- 1536 · NDD-Origin (skipped)
- 2048 · NDD-Origin (skipped)
- 2560 · NDD-Origin (skipped), JDD (timeout)

**Cumulative nodes created.** No counter from JavaBDD, JavaBDD-C, JSylvan, DD-BDD, CUDD, Sylvan, OxiDD-BDD, Adiar-BDD.

**Manager-resident nodes at end.** No counter from JDD, JSylvan, Sylvan, Adiar-BDD.

![Picotrav Runtime](picotrav/figures/picotrav_time_sec.png)

![Picotrav Runtime (log scale)](picotrav/figures/picotrav_time_sec_log.png)

![Picotrav Peak RSS](picotrav/figures/picotrav_max_rss_kb.png)

![Picotrav Peak RSS (log scale)](picotrav/figures/picotrav_max_rss_kb_log.png)

![Picotrav Nodes created](picotrav/figures/picotrav_nodes_created.png)

![Picotrav Nodes alive](picotrav/figures/picotrav_nodes_alive.png)


## QBF

[Raw measurements](qbf/metrics.csv)

Missing points

- 512 · NDD-Origin (timeout)
- 1023 · NDD-Origin (skipped)
- 1536 · NDD-Origin (skipped)
- 2048 · NDD-Origin (skipped)

**Cumulative nodes created.** No counter from JavaBDD, JavaBDD-C, JSylvan, DD-BDD, CUDD, Sylvan, OxiDD-BDD, Adiar-BDD.

**Manager-resident nodes at end.** No counter from JDD, JSylvan, Sylvan, Adiar-BDD.

![QBF Runtime](qbf/figures/qbf_time_sec.png)

![QBF Runtime (log scale)](qbf/figures/qbf_time_sec_log.png)

![QBF Peak RSS](qbf/figures/qbf_max_rss_kb.png)

![QBF Peak RSS (log scale)](qbf/figures/qbf_max_rss_kb_log.png)

![QBF Nodes created](qbf/figures/qbf_nodes_created.png)

![QBF Nodes alive](qbf/figures/qbf_nodes_alive.png)


## Apply

[Raw measurements](apply/metrics.csv)

Missing points

- 60-and · NDD-Origin (timeout)
- 64-and · NDD-Origin (skipped)
- 56-or · NDD-Origin (timeout)
- 60-or · NDD-Origin (skipped)
- 64-or · NDD-Origin (skipped)

**Cumulative nodes created.** No counter from JavaBDD, JavaBDD-C, JSylvan, DD-BDD, CUDD, Sylvan, OxiDD-BDD, Adiar-BDD.

**Manager-resident nodes at end.** No counter from JDD, JSylvan, Sylvan, Adiar-BDD. Partial counts from NDD-Origin.

![Apply Runtime](apply/figures/apply_time_sec.png)

![Apply Runtime (log scale)](apply/figures/apply_time_sec_log.png)

![Apply Peak RSS](apply/figures/apply_max_rss_kb.png)

![Apply Peak RSS (log scale)](apply/figures/apply_max_rss_kb_log.png)

![Apply Nodes created](apply/figures/apply_nodes_created.png)

![Apply Nodes alive](apply/figures/apply_nodes_alive.png)

![Apply Process wall time (log scale)](apply/figures/apply_wall_sec_log.png)


## RelProd

[Raw measurements](relprod/metrics.csv)

Missing points

- 44-next · NDD-Origin (timeout)
- 50-next · NDD-Origin (skipped)
- 56-next · NDD-Origin (skipped)
- 44-prev · NDD-Origin (timeout)
- 50-prev · NDD-Origin (skipped)
- 56-prev · NDD-Origin (skipped)

**Cumulative nodes created.** No counter from JavaBDD, JavaBDD-C, JSylvan, DD-BDD, CUDD, Sylvan, OxiDD-BDD, Adiar-BDD.

**Manager-resident nodes at end.** No counter from JDD, JSylvan, Sylvan, Adiar-BDD.

![RelProd Runtime](relprod/figures/relprod_time_sec.png)

![RelProd Runtime (log scale)](relprod/figures/relprod_time_sec_log.png)

![RelProd Peak RSS](relprod/figures/relprod_max_rss_kb.png)

![RelProd Peak RSS (log scale)](relprod/figures/relprod_max_rss_kb_log.png)

![RelProd Nodes created](relprod/figures/relprod_nodes_created.png)

![RelProd Nodes alive](relprod/figures/relprod_nodes_alive.png)

![RelProd Process wall time (log scale)](relprod/figures/relprod_wall_sec_log.png)


## McNet

[Raw measurements](mcnet/metrics.csv)

Missing points

- 20 · NDD-Origin (timeout)
- 24 · NDD-Origin (skipped)
- 30 · NDD-Origin (skipped)
- 40 · NDD-Origin (skipped)
- 52 · NDD-Origin (skipped)

**Cumulative nodes created.** No counter from JavaBDD, JavaBDD-C, JSylvan, DD-BDD, CUDD, Sylvan, OxiDD-BDD, Adiar-BDD.

**Manager-resident nodes at end.** No counter from JDD, JSylvan, Sylvan, Adiar-BDD.

![McNet Runtime](mcnet/figures/mcnet_time_sec.png)

![McNet Runtime (log scale)](mcnet/figures/mcnet_time_sec_log.png)

![McNet Peak RSS](mcnet/figures/mcnet_max_rss_kb.png)

![McNet Peak RSS (log scale)](mcnet/figures/mcnet_max_rss_kb_log.png)

![McNet Nodes created](mcnet/figures/mcnet_nodes_created.png)

![McNet Nodes alive](mcnet/figures/mcnet_nodes_alive.png)
