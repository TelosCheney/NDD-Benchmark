# NDD Benchmark

[English](README.md) · [简体中文](README.zh-CN.md)

This suite evaluates Node Decision Diagrams (NDDs) against BDD implementations on 11 workloads, from combinatorial search to symbolic model checking. NDD groups adjacent Boolean variables into fields and labels edges of the outer diagram with BDDs. The measurements show how that representation affects construction, Boolean operations, quantification, and counting. Where available, the CSVs record outer nodes and label BDD nodes separately.

**[All figures](results/README.md) · [Interactive explorer](results/explorer.html) · [Raw measurements](results/metrics.csv) · [Run configuration](results/run.json)**

The figure gallery includes linear and logarithmic plots for runtime and peak RSS, plus cumulative node creation and final manager-resident node counts for every workload. Download and open `explorer.html` in a browser to select implementations and inspect exact counts offline. [Node statistics CSV](results/node-statistics.csv)

[Implementations](#implementations) · [Workloads](#workloads-and-inputs) · [Results](#results) · [Reproduce](#reproduce)

## Implementations

| Name in the results | Implementation and integration |
| --- | --- |
| **NDD** | The optimized JNDD engine from `XJTU-NetVerify/NDD` `main`, pinned at `0e0512ae`. It uses structure-of-arrays storage, field labels, operation caches and memoized counting and quantification. [NDD submodule](libraries/ndd) |
| **NDD-Parallel** | The native NDD engine based on the `parallel` branch, pinned at `1370463`, with plain BDD labels and six Lace workers. [NDD-Parallel submodule](libraries/ndd-parallel) |
| **NDD-Origin** | The original object-based NDD engine and its original label implementation. [Source](libraries/ndd-origin) |
| **JDD** | A pure-Java BDD implementation, used through its native Java API. [Source](libraries/jdd) |
| **JavaBDD** | JavaBDD with its pure-Java factory. [Source](libraries/javabdd) |
| **JavaBDD-C** | The same JavaBDD interface with the native BuDDy factory via JNI. The standard BuDDy node layout supports the workloads with over 1,023 variables. [JNI source](libraries/javabdd/buddy_jni.c) |
| **JSylvan** | Java bindings for Sylvan v1.4.1. The suite builds the matching JNI library. [Source](libraries/jsylvan) |
| **DD-BDD** | The C# DecisionDiagrams BDD engine, accessed through an embedded .NET 8 host. [Source](libraries/decisiondiagrams) |
| **BuDDy** | The native BuDDy BDD library, called directly from C++. [Source](libraries/buddy) |
| **CUDD** | The CUDD BDD engine with its built-in complemented edges. [Source](libraries/cudd) |
| **Sylvan** | The native parallel Sylvan BDD library, with complemented edges and six Lace workers in this campaign. [Source](libraries/sylvan) |
| **OxiDD-BDD** | OxiDD's Rust BDD manager through its C++ bindings. [Source](libraries/oxidd) |
| **Adiar-BDD** | Adiar's external-memory BDD implementation with the TPIE dependency. [Source](libraries/adiar) |

[Adapters](backends/) connect these implementations to shared C++ workloads. For N-Queens, NDD, NDD-Origin, JavaBDD and JSylvan use their original Java entry points. NDD-Parallel uses the native solver with the same one-hot field encoding and fixed conjunction order as the serial NDD entry. The remaining N-Queens backends use the pairwise construction in `benchmarks/nqueens/src/`. Git submodules under `libraries/` pin the decision diagram libraries and their build dependencies.

## Workloads and inputs

| Workload | Input and measured computation |
| --- | --- |
| [N-Queens](benchmarks/nqueens/) | Put N mutually nonattacking queens on an N×N board. Each row is one field for NDD. The sweep uses N=8–13 and checks known solution counts. |
| [Tic-Tac-Toe](benchmarks/tic-tac-toe/) | Count 4×4×4 boards with exactly 21 X cells and no monochromatic winning line. Scale is the number of unpinned cells. The localized layout incorporates pinned O cells during cardinality construction and orders constraints by locality. |
| [Game of Life](benchmarks/game-of-life/) | Build a symbolic predecessor relation on a finite rectangle and count states with no predecessor. The grid uses no symmetry reduction. All NDD series use per-call memoization for single-field existential quantification. |
| [Hamiltonian Cycle](benchmarks/hamiltonian-cycle/) | Count undirected Hamiltonian cycles on rectangular grids using the visitation-time encoding. |
| [Knight's Tour](benchmarks/knights-tour/) | Count directed open knight's tours with binary positions and no revisits. Two consecutive steps share each NDD field in this campaign. |
| [CNF](benchmarks/cnf/) | Conjoin a balanced tree of DIMACS clauses for a 15-seed XOR recurrence. An instance has 32,768 satisfying assignments. NDD uses fields of four adjacent variables. |
| [Picotrav](benchmarks/picotrav/) | Compile two equivalent BLIF ripple-carry adders with different carry logic, and compare corresponding output functions. Scale is adder width. |
| [QBF](benchmarks/qbf/) | Compile and solve QCIR formulas. Each existential output must equal the XOR of two neighboring universal inputs. |
| [Apply](benchmarks/apply/) | Rebuild a pair of serialized Boolean diagrams over crossing cardinality groups. Measure AND and OR separately. |
| [RelProd](benchmarks/relprod/) | Apply Next and Prev to a fixed-cardinality state set and an interleaved modulo-increment relation. Java adapters implement the variable copy by equality projection. |
| [McNet](benchmarks/mcnet/) | Build and analyze an asynchronous PNML network of independent switches, counting reachable and deadlock states. |

[Bundled inputs and data manifest](data/README.md) · [Deterministic input generator](suite/scale.py) · [Instance selection](suite/instances.py)

## Results

The release covers **57 instances across 13 implementations**. NDD and the optimized NDD-Parallel both completed all 57. The combined CSV records 702 successful configurations, 14 timeouts, one heap exhaustion, and 24 larger configurations skipped after a resource limit. [Parallel scale run](results/diagnostics/ndd-parallel/optimized-scale-run.json) · [Tic-Tac-Toe run](results/diagnostics/ndd-parallel/optimized-tic-tac-toe-run.json)

- **NDD-Parallel.** At the largest paired inputs, the six-worker engine was faster than NDD in seven of 13 series and used less peak RSS in all 13. N-Queens 13 took 6.33 s versus 16.14 s (2.55×) and 935 MiB versus 2,337 MiB. Tic-Tac-Toe 64 and Knight's Tour 9×3 were 1.88× and 2.02× faster. Apply OR 64 took 14.0 ms versus 36.0 ms for the operation, with process wall times of 214 ms and 215 ms. [Comparison CSV](results/comparison.csv) · [Parallel NDD validation](results/diagnostics/ndd-parallel/README.md)
- **Picotrav.** NDD remained the fastest at adder width 2,560 with 9.49 s and 2,059 MiB peak RSS. NDD-Parallel took 27.57 s with 502 MiB. The largest paired JDD measurement is width 2,048. [Picotrav data](results/picotrav/metrics.csv)
- **Runtime and memory favor different engines.** At the paired sizes in the table, NDD used less time than JDD in six of the 13 series. JDD had lower peak RSS in all 13. NDD's largest paired gains in runtime over JDD were on Picotrav and CNF, while JDD finished the largest Apply, QBF, Hamiltonian Cycle, RelProd and McNet comparisons with less runtime and less memory. [Comparison CSV](results/comparison.csv)
- **Game of Life.** NDD-Parallel completed 6×4 in 11.91 s after the dispatch and collection optimizations, down from 14.44 s. NDD took 10.31 s. The memoized Origin run took 15.5 times as long as NDD at 4×4 and reached the 500 s limit at 5×4. [Parallel projection diagnostic](results/diagnostics/ndd-parallel/README.md) · [Origin diagnostic](results/diagnostics/game-of-life/README.md)

<!-- RELEASE-COMPARISONS:BEGIN -->
Each row uses the largest instance completed by NDD. Runtime and RSS ranks are among the backends that completed that instance, with rank 1 best. The JDD and NDD-Origin columns give the baseline divided by NDD as **time / memory**. Values above 1 favor NDD. The last column divides NDD by NDD-Parallel, with values above 1 favoring NDD-Parallel. An `@` marks the largest shared successful instance when it differs from the row's instance. A dash means the two engines have no successful instance in common. Game of Life uses the memoized Origin variant described below.

| Workload | Largest instance | NDD time / RSS | Time / RSS rank | Fastest / lowest RSS | JDD / NDD | NDD-Origin / NDD | NDD / NDD-Parallel |
| --- | --- | ---: | ---: | --- | ---: | ---: | ---: |
| N-Queens | 13 | 16.1 s / 2,337 MiB | 2/13 · 5/13 | NDD-Parallel / Adiar-BDD | 16× / 0.766× | 5.46× / 2.69× | 2.55× / 2.5× |
| Tic-Tac-Toe | 64 | 10.7 s / 1,476 MiB | 4/13 · 9/13 | JSylvan / Adiar-BDD | 3.78× / 0.383× | 19.3× / 2.79× | 1.88× / 1.73× |
| Game of Life | 6×4 | 10.3 s / 1,247 MiB | 7/8 · 7/8 | Sylvan / Sylvan | 15.6× / 0.229× @ 5×4 | 15.5× / 2.41× @ 4×4 | 0.865× / 1.3× |
| Hamiltonian Cycle | 11×4 | 5.52 s / 1,352 MiB | 10/12 · 11/12 | Sylvan / Adiar-BDD | 0.353× / 0.169× | — | 0.791× / 6.69× |
| Knight's Tour | 9×3 | 17.1 s / 1,611 MiB | 3/13 · 9/13 | NDD-Parallel / Adiar-BDD | 5.62× / 0.218× | 8.54× / 3.69× | 2.02× / 13.3× |
| CNF Compilation | 960 | 10.5 s / 3,091 MiB | 3/12 · 7/12 | Sylvan / Adiar-BDD | 23.1× / 0.81× | 30.2× / 4.46× @ 640 | 0.924× / 2.75× |
| Picotrav | 2560 | 9.49 s / 2,059 MiB | 1/11 · 9/11 | NDD / Adiar-BDD | 24.1× / 0.643× @ 2048 | — | 0.344× / 4.1× |
| QBF | 2048 | 1.68 s / 1,127 MiB | 9/12 · 11/12 | CUDD / Adiar-BDD | 0.241× / 0.139× | — | 0.821× / 7.31× |
| Apply AND | 64-and | 37.1 ms / 92 MiB | 11/12 · 11/12 | JavaBDD-C / Sylvan | 0.0488× / 0.616× | 3,089× / 2.29× @ 56-and | 2.7× / 1.53× |
| Apply OR | 64-or | 36 ms / 93.7 MiB | 11/12 · 11/12 | JavaBDD-C / Sylvan | 0.053× / 0.6× | — | 2.57× / 1.52× |
| RelProd Next | 56-next | 30.2 ms / 96.1 MiB | 11/12 · 11/12 | Sylvan / Sylvan | 0.753× / 0.634× | — | 1.38× / 1.52× |
| RelProd Prev | 56-prev | 30 ms / 95.2 MiB | 12/12 · 11/12 | Sylvan / Sylvan | 0.743× / 0.604× | — | 1.06× / 1.38× |
| McNet | 52 | 4.09 s / 449 MiB | 11/12 · 11/12 | Sylvan / Sylvan | 0.268× / 0.181× | — | 0.757× / 2.35× |

[Download the comparison data](results/comparison.csv)
<!-- RELEASE-COMPARISONS:END -->

On CNF at 640 variables, NDD and NDD-Origin each created 15.4 million outer nodes. Model counting took 110.1 s in NDD-Origin, which converts its result to a BDD, and 0.54 s in NDD, which counts directly on the outer diagram. At 960 variables, NDD-Origin exhausted its 8 GiB JVM heap while adding edges during conjunction. [CNF measurements](results/cnf/metrics.csv)

In Apply OR at 64 variables, NDD spent 36.0 ms in the timed operation and 215 ms end to end. JDD spent 1.91 ms in the operation and 65.9 ms end to end. The first NDD-Origin OR case hit the process limit after reconstructing both inputs. [Apply measurements](results/apply/metrics.csv)

## Measurement protocol

- Each workload uses the same inputs and variable order, with dynamic reordering disabled. The NDD implementations share field widths and plain BDD label ordering. Sylvan, JSylvan and NDD-Parallel each use six workers. The remaining backends use one.
- The container is capped at 16 GiB with swap disabled. NDD and NDD-Origin use a JVM heap limit of 12 GiB for Knight's Tour, 8 GiB for N-Queens and CNF, 4 GiB for Tic-Tac-Toe, and 2 GiB elsewhere. NDD-Parallel applies the same limits to its native diagram budget. The other backends receive a 4 GiB memory setting for N-Queens and CNF and 2 GiB elsewhere. GNU `time` measures process peak RSS, including startup and native allocation.
- The time limit is 500 seconds per process. A resource failure leaves a gap in the figures. The CSV gives the status and available logs. The runner skips a backend at larger comparable sizes after it reaches a resource limit.
- NDD-Parallel uses the native N-Queens entry and the same JNI workload adapter as NDD elsewhere. Tic-Tac-Toe uses scalar ITE so collection can run between its steps. The scale configuration collects after 1,024 admissions for Tic-Tac-Toe and Apply, 4,096 for Hamiltonian Cycle, Picotrav and McNet, and 128 for the remaining JNI workloads. [GC pilot results](results/diagnostics/ndd-parallel/README.md)
- N-Queens times include initialization. Its original JavaBDD and JSylvan entry points use process wall time. Apply and RelProd plot the timed operation separately from end-to-end wall time. McNet includes symbolic model construction.
- The published table uses one observation per configuration. The release ran on an Intel Core i7-14700KF under Linux with the toolchain versions recorded in the manifest. Scale selection uses measured NDD timings and known-answer checks. Apply and RelProd keep their countable inputs within the verification range, so the operations remain in the tens of milliseconds. QBF's largest tested instance took 1.68 s in NDD. These series describe the supplied input families. [Run configuration](results/run.json) · [Scale manifest](suite/release-scales.json) · [Calibration notes](suite/release-calibration.md)

The raw CSV has one row per workload, instance, implementation and repetition. `time_sec` is the runtime used in the comparison plots, `wall_sec` covers the whole process and `max_rss_kb` is peak RSS in KiB. `status` and `detail` explain missing measurements, and `stdout` and `stderr` locate the per-case logs. [Raw CSV](results/metrics.csv)

## Reproduce

Use Linux or WSL with Docker, Git and Bash. Initialize the pinned libraries, build the toolchain image and install the .NET 8 SDK under `.build/` for DD-BDD.

```sh
git clone --recurse-submodules https://github.com/TelosCheney/NDD-Benchmark.git
cd NDD-Benchmark
docker build -t ndd-benchmark-toolchain:local .
scripts/bootstrap_dotnet
scripts/container python3 scripts/run_benchmarks.py --profile smoke --jobs 6 --output .build/smoke
```

Run the complete release matrix and generate its figures and standalone explorer. The example writes a separate directory so the published data can be inspected alongside the rerun.

```sh
scripts/container python3 scripts/run_benchmarks.py --profile scale \
  --scale-config suite/release-scales.json --ttt-layout localized --ttt-field-width 8 \
  --cnf-field-width 4 --knights-field-steps 2 --life-projection memoized --sylvan-workers 6 \
  --ndd-parallel-workers 6 --timeout 500 --skip-after-timeout --jobs 6 --output .build/reproduction
scripts/container python3 scripts/publish_scale_results.py .build/reproduction --release
```

The runner measures one configuration at a time and flushes its CSV row as soon as it finishes. `--jobs 6` sets the build parallelism. `--sylvan-workers 6` and `--ndd-parallel-workers 6` set the worker counts for the respective engines. Add `--targets NDD-Parallel` to measure only the parallel engine. `--benchmark` and `--instance` select workloads and inputs. [Data guide](data/README.md)

```sh
scripts/container benchmarks/nqueens/scripts/run --profile scale --instance 11 12 \
  --targets NDD NDD-Origin JDD --output .build/queens-check
```

`--no-build` uses the native workload executables already built for the selected tasks. The release inputs are bundled or generated offline. External corpora for other profiles can be imported with `scripts/fetch_data.py`.

Use `scripts/container python3 scripts/supplement_node_counts.py --jobs 6` to reproduce the supplemental node statistics. It reads the released performance CSV and writes its checkpoints and output table under `.build/node-supplement/`. `--targets` selects backends, and `--memory-mib` sets the scheduling budget for concurrent processes.

## Repository layout and provenance

| Directory | Contents |
| --- | --- |
| `benchmarks/` | Workload source, per-task input examples and local runners |
| `libraries/` | Pinned upstream libraries and original Java/.NET snapshots |
| `backends/` | Native, Java and .NET adapters |
| `suite/` | Native build configuration, data generation and benchmark selection |
| `data/` | External dataset manifest and local input cache |
| `results/` | Release CSV, run metadata, per-case logs and plots |

Selected upstream workloads and their local modifications are documented with the license and exact source revisions. [Native workload provenance](suite/native/README.md)
