# NDD Benchmark — implementation scaling

[English](README.md) · [简体中文](README.zh-CN.md)

The `ndd-performance` branch compares serial NDD, six-worker CPU NDD and resident CUDA NDD. The broader comparison between decision-diagram libraries is available on [main](https://github.com/TelosCheney/NDD-Benchmark/tree/main).

**[All figures](results/README.md) · [Offline explorer](results/explorer.html) · [Raw measurements](results/metrics.csv) · [Run manifest](results/run.json)**

## Implementations

| Name | Implementation |
| --- | --- |
| **NDD** | Serial Java NDD with SoA storage and one worker. [Pinned library](libraries/ndd) |
| **NDD-Parallel** | Native CPU NDD with six Lace workers and BDD labels. [Pinned library](libraries/ndd-parallel) |
| **NDD-GPU** | Resident CUDA NDD with inline bitset labels and cooperative command scheduling. [Engine and experiments](experiments/ndd-gpu/resident/multiblock/) |

## Workloads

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

The expanded workloads use the same generated families as main. The GPU uses resident Apply and RelProd and specialized frontier or decomposition methods for the other six tasks. [GPU methods and validation](results/diagnostics/extended-scales/README.md) · [Further scaling](results/diagnostics/upper-scales/README.md)


## Measurement

Every row represents a fresh process. Cold wall time covers input construction, initialization, solving, counting and cleanup. The selected CUDA paths reflect the earlier workload-specific measurements. The matrix measures practical configurations, with different field encodings for CPU and GPU N-Queens and Tic-Tac-Toe. Both RSS figures overlay GPU VRAM reservation as a dashed line on the same MiB axis. [Comparison table](results/comparison.csv)

| Instance | Serial NDD | Six-worker CPU | GPU | Count |
| --- | ---: | ---: | ---: | ---: |
| N-Queens 14 | 145.203 s | 44.322 s | 2.703 s | 365,596 |
| Tic-Tac-Toe 64 cells, 21 X | 11.091 s | 6.413 s | 0.552 s | 136,288 |
| Tic-Tac-Toe 64 cells, 22 X | 102.539 s | 36.600 s | 1.823 s | 9,734,400 |
| Game of Life 6×4 | 8.119 s | 10.099 s | 0.393 s | 0 |
| Game of Life 7×4 | 18.654 s | 18.483 s | 0.617 s | 0 |

Life uses three cold processes per configuration. The larger CPU operation caches resolve the original 7×4 timeout at the original 2 GiB budget. NDD-Parallel still starts six workers, and the one-bit Apply and EXISTS fast path runs on the caller. N-Queens and the earlier Tic-Tac-Toe points retain their original observations. The new 22-X Tic-Tac-Toe point uses larger manager budgets and one cold process per backend. [Life CPU diagnosis](results/diagnostics/life-cpu-cache/README.md) · [Run provenance](results/run.json)

## Reproduce

Use Linux or WSL with a CUDA-capable NVIDIA driver, a CUDA toolkit with NVRTC and device headers, JDK 17, CMake with Ninja or Make, a C++ compiler, Bison, Flex, Boost headers, GNU time and Python with Matplotlib. Initialize the pinned submodules. Set `JAVA_HOME` and `CUDA_PATH` to the installed JDK and toolkit. On split CUDA installations, the GPU build accepts `NDD_CUDA_INCLUDE`, `NDD_CUDA_DEVICE_INCLUDE`, `NDD_NVRTC_INCLUDE` and `NDD_GPU_NVRTC`.

```sh
git submodule update --init --recursive
python3 scripts/run_ndd_scaling.py --build --output .build/ndd-scaling/reproduction
python3 scripts/publish_ndd_scaling.py .build/ndd-scaling/reproduction --output .build/ndd-scaling/gallery
```

Use `--repeats 5` for repeated measurements, `--benchmark nqueens --instance 8 14` for two board sizes, or `--instance 64-X22` for the new Tic-Tac-Toe point. With an existing prepared tree, use `--prepared .build/ndd-performance` and the same CUDA build.

## Repository layout

- [suite/ndd_scaling.py](suite/ndd_scaling.py) defines the scale matrix and backend configurations.
- [scripts/run_ndd_scaling.py](scripts/run_ndd_scaling.py) measures the matrix. [scripts/publish_ndd_scaling.py](scripts/publish_ndd_scaling.py) produces the static plots and standalone explorer.
- [benchmarks/](benchmarks/) and [backends/](backends/) provide the workload inputs and CPU adapters. [experiments/ndd-gpu/](experiments/ndd-gpu/) contains the CUDA implementation and development harnesses.
- [results/](results/) contains this branch’s comparison. [GPU development diagnostics](results/diagnostics/ndd-gpu-resident/) preserve the measurements behind the tuning choices.
