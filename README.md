# NDD Benchmark

[English](README.md) · [简体中文](README.zh-CN.md)

This suite compares Node Decision Diagrams (NDDs) with binary decision diagram implementations on eleven reproducible workloads. It measures construction, Boolean operations, quantification, relations, model checking, and model counting. NDD groups adjacent Boolean variables into fields and uses a BDD to label each edge of the outer diagram. The CSVs report outer nodes and label nodes separately when available.

**[Raw measurements](results/metrics.csv) · [All figures](results/README.md) · [Run configuration](results/run.json)**

## Implementations

| Name in the results | Implementation and integration |
| --- | --- |
| **NDD** | The optimized JNDD engine from the upstream NDD `main`, pinned by the [NDD submodule](libraries/ndd). It uses structure-of-arrays storage, field labels, operation caches and memoized counting and quantification. |
| **NDD-Origin** | The original object-based NDD engine and its original label implementation. [Source](libraries/ndd-origin) |
| **JDD** | A pure-Java BDD implementation, used through its native Java API. [Source](libraries/jdd) |
| **JavaBDD** | JavaBDD with its pure-Java factory. [Source](libraries/javabdd) |
| **JavaBDD-C** | The same JavaBDD interface with the native BuDDy factory via JNI. [JNI source](libraries/javabdd/buddy_jni.c) |
| **JSylvan** | Java bindings for Sylvan v1.4.1. The suite builds the matching JNI library. [Source](libraries/jsylvan) |
| **DD-BDD** | The C# DecisionDiagrams BDD engine, accessed through an embedded .NET 8 host. [Source](libraries/decisiondiagrams) |
| **BuDDy** | The native BuDDy BDD library, called directly from C++. [Source](libraries/buddy) |
| **CUDD** | The CUDD BDD engine with its built-in complemented edges. [Source](libraries/cudd) |
| **Sylvan** | The native parallel Sylvan BDD library, with complemented edges and six Lace workers in this campaign. [Source](libraries/sylvan) |
| **OxiDD-BDD** | OxiDD's Rust BDD manager through its C++ bindings. [Source](libraries/oxidd) |
| **Adiar-BDD** | Adiar's external-memory BDD implementation with the TPIE dependency. [Source](libraries/adiar) |

[Adapters](backends/) connect these implementations to shared C++ workloads. For N-Queens, NDD, NDD-Origin, JavaBDD and JSylvan use their original Java entry points. Other N-Queens backends use the pairwise construction in `nqueens/src/`. The source tree does not contain task-specific Git submodules.

## Workloads and inputs

| Workload | Input and measured computation |
| --- | --- |
| [N-Queens](nqueens/) | Put N mutually nonattacking queens on an N×N board. Each row is one field for NDD. The sweep uses N=8–13 and checks known solution counts. |
| [Tic-Tac-Toe](benchmarks/tic-tac-toe/) | Count 4×4×4 boards with exactly 21 X cells and no monochromatic winning line. Scale is the number of unpinned cells. The localized layout incorporates pinned O cells during cardinality construction and orders constraints by locality. |
| [Game of Life](benchmarks/game-of-life/) | Build a symbolic predecessor relation on a finite rectangle and count states with no predecessor. The measured variant uses no symmetry reduction. |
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

<!-- RELEASE-COMPARISONS:BEGIN -->
<!-- RELEASE-COMPARISONS:END -->

## Measurement protocol

- All active backends run the same input and variable order within each workload, with dynamic reordering disabled. Both NDD versions use the same field widths. Sylvan and JSylvan each use six workers; the other backends use one.
- The container is capped at 16 GiB with swap disabled. The CSV records each backend's memory setting and the actual process peak RSS from GNU `time`. JVM startup and native allocation both contribute to peak RSS.
- The time limit is 500 seconds per process. A resource failure leaves an empty figure point; the CSV gives the status and available logs. The runner skips a backend at larger comparable sizes after it reaches a resource limit.
- N-Queens times include initialization. Apply and RelProd plot the timed operation separately from end-to-end wall time. McNet includes symbolic model construction. Raw logs preserve the operation phases and known answers.
- The campaign uses scales selected from current NDD timings. Count-based families stay within the common exact-integer range of the adapters. Published short-duration series report the observed scale limit in the figure gallery.

## Reproduce

Use Linux or WSL with Docker, Git and Bash. Initialize the pinned libraries, build the toolchain image and install the .NET 8 SDK under `.build/` for DD-BDD.

```sh
git clone --recurse-submodules https://github.com/TelosCheney/NDD-Benchmark.git
cd NDD-Benchmark
docker build -t ndd-benchmark-toolchain:local .
scripts/bootstrap_dotnet
scripts/container python3 scripts/run_benchmarks.py --profile smoke --jobs 6 --output .build/smoke
```

Run the complete release matrix and generate its figures. The example writes a separate directory so the published data can be inspected alongside the rerun.

```sh
scripts/container python3 scripts/run_benchmarks.py --profile scale \
  --scale-config suite/release-scales.json --ttt-layout localized --ttt-field-width 8 \
  --cnf-field-width 4 --knights-field-steps 2 --sylvan-workers 6 \
  --timeout 500 --skip-after-timeout --jobs 6 --output results/reproduction
scripts/container python3 scripts/publish_scale_results.py results/reproduction --release
```

For a targeted run, use `--benchmark`, `--instance` or `--targets`. Each task also has a wrapper, such as `scripts/container benchmarks/tic-tac-toe/scripts/run --targets NDD JDD`. `--no-build` uses the executables already built for the selected workloads. The release inputs are either bundled or generated offline. External corpora for other profiles can be imported with `scripts/fetch_data.py`. [Data guide](data/README.md)

## Repository layout and provenance

| Directory | Contents |
| --- | --- |
| `benchmarks/`, `nqueens/` | Workload source, per-task input examples and local runners |
| `libraries/` | Pinned upstream libraries and original Java/.NET snapshots |
| `backends/` | Native, Java and .NET adapters |
| `suite/` | Native build configuration, data generation and benchmark selection |
| `data/` | External dataset manifest and local input cache |
| `results/` | Release CSV, run metadata, per-case logs and plots |

Selected upstream workloads and their local modifications are documented with the license and exact source revisions. [Native workload provenance](suite/native/README.md)
