# Parallel NDD validation

## Optimized release

The current results use `1370463` with six workers. Non-splitting Boolean operations and projection on one-bit BDD fields now run on the admitted caller. The engine also reuses collection buffers, leases recycled node IDs in batches, and uses one native admission for ITE. [Scale run configuration](optimized-scale-run.json)

The scale run supplies 51 published points. A separate six-point Tic-Tac-Toe run uses scalar ITE so GC can collect temporary nodes between its steps. At 64 free cells the scalar run took 5.67 s with 855 MiB peak RSS. The fused ITE probes used about 1.2 GiB at each tested collection interval. All 57 published points match the serial answers and use the release inputs, field widths, and memory limits. [Tic-Tac-Toe run configuration](optimized-tic-tac-toe-run.json) · [Current release data](../../metrics.csv)

At the largest paired sizes, CNF 960 dropped from 15.75 s to 11.39 s, Hamiltonian Cycle 11×4 from 9.77 s to 6.98 s, and QBF 2048 from 2.90 s to 2.05 s. Apply OR 64 dropped from 318 ms to 214 ms in process wall time. Picotrav 2,560 took 27.57 s, compared with 9.49 s for serial NDD. The original parallel measurements are in Benchmark commit `89028c7`. [Current comparisons](../../comparison.csv) · [First release configuration](run.json)

## First parallel release

The native branch and Java SoA engine use separate node stores and schedulers. The native branch already had residual pruning, shared and worker-local operation caches, and memoized model counting. The port added direct two-branch apply for one-bit fields, an equal-label fast path for single-edge nodes, and admission fast paths for trivial and cached operations. The final revision also uses an exact per-call memo for single-bit projection when the traversal does not split into tasks. The field limit rose from 256 to 8,192, and the reachable-node query leaves creation and GC counters intact. [Native branch](https://github.com/XJTU-NetVerify/NDD/tree/parallel)

### Algorithm A/B

The baseline is `ac6fb5c`, which adds field capacity and node inspection to branch tip `6aa3277`. The apply-only variant adds the Boolean apply and admission changes and retains the bounded projection cache. Each row gives the median of three independent processes at six workers and the same GC interval of 128 admissions. N-Queens uses plain BDD labels, the historical variable order, the original one-hot field encoding, and the fixed left fold. All paired results agree. [A/B samples](algorithm-ab.csv)

| Workload | Baseline | Apply-only | Phase observation |
| --- | ---: | ---: | --- |
| N-Queens 13 | 6.77 s | 6.78 s | 9.36 million outer nodes in both variants |
| Tic-Tac-Toe 62 | 2.35 s | 2.45 s | 4,871 to 3,638 top-level Lace runs |
| Apply OR 64 | 14.2 ms | 13.6 ms | 0.769 s process wall time in both variants |
| Game of Life 4×4 | 3.83 s | 3.25 s | 3.29 s to 2.73 s in projection |
| QBF 2048 | 4.07 s | 3.15 s | 3.52 s to 2.70 s in prenex quantification |

The 6×4 Game of Life apply-only probe was stopped after 115 s during predecessor construction. The fixed-size cache had to serve all subproblems of each existential call. The full projection memo removes those evictions. In the follow-up pilot 6×4 completed in 14.40 s, with 7.94 s in quantification, peak RSS of 966 MiB, and the same answer as the serial engine. The 4×4 pilot took 1.26 s, and QBF 2048 took 3.00 s. These pilots used six workers and the same input, field width, timing boundaries, and budget as the apply-only runs. [Workload pilots](workload-pilots.csv)

In the controlled worker comparison with the apply-only variant, N-Queens 13 went from 22.59 s with one worker to 6.78 s with six (3.33×). Tic-Tac-Toe 62 went from 5.82 s to 2.45 s (2.37×). Game of Life 4×4 and QBF 2048 produced zero task splits at the default threshold of four, so six workers did not speed up these probes. The release comparison against Java SoA includes differences in data layout, GC, and runtime. [A/B samples](algorithm-ab.csv)

The first release logs record task steals in N-Queens, Tic-Tac-Toe, Knight's Tour, CNF and Apply. The other six workloads used the same six-worker configuration and recorded zero steals.

### Collection interval

The C engine keeps its upstream default of 128 admissions. The scale runner uses 1,024 on Tic-Tac-Toe and Apply. At Apply OR 64 this reduced collections from 364 to 45 and input reconstruction from 709 ms to 247 ms. Tic-Tac-Toe 62 runtime decreased from 2.45 s to 2.24 s with peak RSS rising from 352 MiB to 536 MiB. For QBF 2048, raising the interval increased both the runtime and peak RSS, so the release uses 128.

The initial 128-admission Hamiltonian Cycle 9×4 and Picotrav 1,023 probes collected 4,310 and 535 times. At 4,096 admissions their runtimes fell from 14.06 s to 2.25 s and from 8.98 s to 3.49 s, respectively, with matching answers. The scale runner uses 4,096 for Hamiltonian Cycle, Picotrav and McNet. Each completed run records the interval, spawned and stolen tasks, collections, and top-level Lace runs. [Workload pilots](workload-pilots.csv) · [Release configuration](run.json)
