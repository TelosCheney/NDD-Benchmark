# NDD Benchmark — implementation scaling

[English](README.md) · [简体中文](README.zh-CN.md)

The `ndd-performance` branch compares three NDD implementations across 11 workloads, from combinatorial search to symbolic model checking. An NDD groups Boolean variables into fields. Its edge labels represent the set of assignments to a field that follow that edge. For comparisons across decision-diagram libraries, see [main](https://github.com/TelosCheney/NDD-Benchmark/tree/main).

**[All figures](results/README.md) · [Interactive explorer](results/explorer.html) · [Raw measurements](results/metrics.csv) · [Run configuration](results/run.json)**

The gallery shows runtime and peak host RSS in linear and logarithmic scales. The memory plots overlay the GPU's device memory reservation. Download and open `explorer.html` in a browser to select implementations and inspect measurements offline.

The GPU-only scaling campaign reaches N=18 on N-Queens and the device-memory limit on Game of Life. [GPU NDD scaling limits](results/README.md#gpu-ndd-scaling-limits)

[Implementations](#implementations) · [Workloads](#workloads-and-inputs) · [Results](#results) · [Measurement protocol](#measurement-protocol) · [Limitations and future work](#limitations-and-future-work) · [Reproduce](#reproduce)

## Implementations

| Name in the results | Edge-label backend | Implementation and integration |
| --- | --- | --- |
| **NDD** | **BDD** | Serial Java NDD on the CPU with structure-of-arrays storage and one worker. N-Queens uses the library's Java solver. [Pinned library](libraries/ndd) |
| **NDD-Parallel** | **BDD** | Native CPU NDD with six Lace workers. N-Queens uses the native solver, and the other workloads call the native engine through JNI. [Pinned library](libraries/ndd-parallel) |
| **NDD-GPU** | **Bitset** | WarpDD's CUDA NDD implementation. The resident engine uses inline bit masks and cooperative command scheduling. The published GPU series also includes workload-specific frontier and decomposition paths. [Pinned WarpDD library](libraries/warpdd/) · [Design notes](libraries/warpdd/DESIGN_NOTES.md) |

## Workloads and inputs

| Workload | Scales | Encoding and input |
| --- | --- | --- |
| [N-Queens](benchmarks/nqueens/) | N=8–14 | Count nonattacking placements. The CPU entries use one-hot rows. CUDA uses compact binary columns and partitions N=14 by the first row. |
| [Tic-Tac-Toe](benchmarks/tic-tac-toe/) | 54–64 unpinned cells with 21 X marks, plus 64 cells with 22 X marks | Count boards with the specified number of X marks and no monochromatic winning line on a 4×4×4 board. The pinned cells and localized line order are shared. CUDA uses four-bit fields and the CPU entries use eight-bit fields. |
| [Game of Life](benchmarks/game-of-life/) | 4×4–7×4 | Count states with no predecessor. All implementations use one-bit fields, the original variable and quantification order, and no symmetry reduction. |
| [Hamiltonian Cycle](benchmarks/hamiltonian-cycle/) | 9×4–13×4 | Count cycles on rectangular grids. |
| [Knight's Tour](benchmarks/knights-tour/) | 8×3–10×3 | Count open, directed tours. |
| [CNF Compilation](benchmarks/cnf/) | 640–1,600 variables | Compile the generated XOR recurrence and count the models. |
| [Picotrav](benchmarks/picotrav/) | 1,536–4,096 adder bits | Check equivalence of two BLIF adder circuits. |
| [QBF](benchmarks/qbf/) | 1,536–6,144 variable pairs | Solve the quantified recurrence. |
| [Apply](benchmarks/apply/) | 60–224 variables | Intersect and unite the generated BDD inputs. |
| [RelProd](benchmarks/relprod/) | 50–128 state bits | Compute the successor and predecessor images. |
| [McNet](benchmarks/mcnet/) | 40–80 switches | Count reachable states and deadlocks. |

The eight added workloads use the same input families as `main`. Apply and RelProd use the resident CUDA operators. Hamiltonian Cycle, Knight's Tour, CNF, Picotrav, QBF and McNet use GPU paths tailored to the input structure. [GPU methods and validation](results/diagnostics/extended-scales/README.md) · [Further scaling](results/diagnostics/upper-scales/README.md)


## Results

The release covers **78 instances across 11 workloads**, with **514 successful runs**. The table gives cold process wall times in seconds at the largest shared instance in each series. [Comparison CSV](results/comparison.csv)

| Workload | Largest instance | NDD (s) | NDD-Parallel (s) | NDD-GPU (s) |
| --- | --- | ---: | ---: | ---: |
| N-Queens | 14 | 145.203 | 44.322 | 2.703 |
| Tic-Tac-Toe | 64 cells, 22 X | 102.539 | 36.600 | 1.823 |
| Game of Life | 7×4 | 18.654 | 18.483 | 0.617 |
| Hamiltonian Cycle | 13×4 | 37.065 | 46.148 | 0.153 |
| Knight's Tour | 10×3 | 136.951 | 50.784 | 0.211 |
| CNF Compilation | 1,600 variables | 23.715 | 31.670 | 0.156 |
| Picotrav | 4,096 adder bits | 26.702 | 79.576 | 0.179 |
| QBF | 6,144 variable pairs | 18.514 | 23.181 | 0.162 |
| Apply AND | 224 variables | 12.084 | 35.793 | 0.959 |
| Apply OR | 224 variables | 13.031 | 34.258 | 1.049 |
| RelProd Next | 128 state bits | 0.410 | 0.659 | 0.601 |
| RelProd Prev | 128 state bits | 0.389 | 0.611 | 0.604 |
| McNet | 80 switches | 26.153 | 40.426 | 0.155 |

- **Tic-Tac-Toe.** Raising the full-board case from 21 to 22 X marks increased serial wall time from 11.091 s to 102.539 s. The 22-X case uses larger CPU manager budgets and has 9,734,400 solutions. [Tic-Tac-Toe measurements](results/tic-tac-toe/metrics.csv) · [Run configuration](results/run.json)
- **Game of Life.** Larger CPU operation caches let both engines complete 7×4 within the original 2 GiB budget. NDD-Parallel starts six workers, and the one-bit Apply and EXISTS fast paths execute on the calling thread. [Life CPU diagnosis](results/diagnostics/life-cpu-cache/README.md)

## Measurement protocol

- Each sample runs in a fresh process. Wall time includes startup, input parsing or reconstruction, initialization, solving, counting and cleanup. The plots use the median of successful samples. Repetition counts vary by batch and implementation. The test machine used an Intel Core i7-14700KF and an NVIDIA GeForce RTX 4070. [Run configuration](results/run.json)
- GNU `time` measures peak host RSS in KiB. `device_bytes` records explicit CUDA device allocations for the workload. The dashed line on each RSS plot shows this reservation in MiB alongside the host series, which includes the GPU process's host RSS. [Raw measurements](results/metrics.csv) · [Memory accounting](results/diagnostics/extended-scales/README.md)

## Limitations and future work

The current matrix pairs BDD edge labels on the CPU with Bitset edge labels on the GPU. N-Queens and Tic-Tac-Toe also use different field encodings across devices, and six workloads use specialized GPU algorithms. The timing and memory differences therefore reflect the full implementation, including the label backend and the algorithm. The release leaves end-to-end GPU NDD with BDD edge labels unmeasured.

One direction for future work is to implement and benchmark **BDD-backed NDD on the GPU**. Comparing the BDD and Bitset backends on the same GPU with matching inputs, field partitions, variable order and operator sequences would isolate the performance impact of the label representation. The CPU BDD runs provide a baseline for comparing runtime and memory across devices.

## Reproduce

Use Linux or WSL with a CUDA-capable NVIDIA driver, a CUDA toolkit with NVRTC and device headers, JDK 17, CMake with Ninja or Make, a C++ compiler, Bison, Flex, Boost headers, GNU time and Python with Matplotlib. Initialize the pinned submodules. Set `JAVA_HOME` and `CUDA_PATH` to the installed JDK and toolkit. On split CUDA installations, the GPU build accepts `NDD_CUDA_INCLUDE`, `NDD_CUDA_DEVICE_INCLUDE`, `NDD_NVRTC_INCLUDE` and `NDD_GPU_NVRTC`.

```sh
git clone --branch ndd-performance --recurse-submodules https://github.com/TelosCheney/NDD-Benchmark.git
cd NDD-Benchmark
python3 scripts/run_ndd_scaling.py --build --output .build/ndd-scaling/reproduction
python3 scripts/publish_ndd_scaling.py .build/ndd-scaling/reproduction --output .build/ndd-scaling/gallery
```

Use `--repeats 5` for repeated measurements, `--benchmark nqueens --instance 8 14` for two board sizes, or `--benchmark tic-tac-toe --instance 64-X22` for the 22-X case. For an existing checkout, initialize its submodules with `git submodule update --init --recursive`. Omit `--build` to reuse the existing CUDA build and select the CPU build tree with `--prepared .build/ndd-performance`.

## Repository layout

- [suite/ndd_scaling.py](suite/ndd_scaling.py) defines the scale matrix and backend configurations.
- [scripts/run_ndd_scaling.py](scripts/run_ndd_scaling.py) measures the matrix. [scripts/publish_ndd_scaling.py](scripts/publish_ndd_scaling.py) produces the static plots and standalone explorer.
- [benchmarks/](benchmarks/) and [backends/](backends/) provide the workload inputs and CPU adapters. [libraries/warpdd/](libraries/warpdd/) pins the `ndd` branch of WarpDD. GPU decision diagram development takes place in [WarpDD](https://github.com/TelosCheney/WarpDD).
- [results/](results/) contains this branch’s comparison. [GPU development diagnostics](results/diagnostics/ndd-gpu-resident/) preserve the measurements behind the tuning choices.
