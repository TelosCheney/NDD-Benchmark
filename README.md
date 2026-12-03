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
| [Tic-Tac-Toe](benchmarks/tic-tac-toe/) | 54–64 unpinned cells, step 2 | Count boards with exactly 21 X cells and no monochromatic winning line on a 4×4×4 board. The pinned cells and localized line order are shared. CUDA uses four-bit fields and the CPU entries use eight-bit fields. |
| [Game of Life](benchmarks/game-of-life/) | 4×4–7×4 | Count states with no predecessor. All implementations use one-bit fields, the original variable and quantification order, and no symmetry reduction. |

## Measurement

Every row represents a fresh process. Cold wall time covers input construction, initialization, solving, counting and cleanup. The selected CUDA paths reflect the earlier workload-specific measurements. The matrix measures practical configurations, with different field encodings for the CPU and GPU N-Queens and Tic-Tac-Toe entries. Host RSS and device reservation are reported separately. Answer mismatches, timeouts and capacity failures are retained in the raw CSV. [Comparison table](results/comparison.csv)

| Instance | Serial NDD | Six-worker CPU | GPU | Count |
| --- | ---: | ---: | ---: | ---: |
| N-Queens 14 | 145.203 s | 44.322 s | 2.703 s | 365,596 |
| Tic-Tac-Toe 64 | 11.091 s | 6.413 s | 0.552 s | 136,288 |
| Game of Life 6×4 | 10.264 s | 11.915 s | 0.433 s | 0 |
| Game of Life 7×4 | 300 s timeout | 300 s timeout | 0.629 s | 0 (GPU) |

The initial release contains one observation per configuration. Of the 51 runs, 49 passed the count check. Life 7×4 uses larger CUDA work queues with the same cooperative schedule as the smaller grids. Both CPU configurations reached the 300 s limit on that grid. [Life measurements](results/game-of-life/metrics.csv)

## Reproduce

Use Linux or WSL with a CUDA-capable NVIDIA driver, a CUDA toolkit with NVRTC and device headers, JDK 17, CMake with Ninja or Make, a C++ compiler, GNU time and Python with Matplotlib. Initialize the pinned submodules. Set `JAVA_HOME` and `CUDA_PATH` to the installed JDK and toolkit. On split CUDA installations, the GPU build accepts `NDD_CUDA_INCLUDE`, `NDD_CUDA_DEVICE_INCLUDE`, `NDD_NVRTC_INCLUDE` and `NDD_GPU_NVRTC`.

```sh
git submodule update --init --recursive
python3 scripts/run_ndd_scaling.py --build --output .build/ndd-scaling/reproduction
python3 scripts/publish_ndd_scaling.py .build/ndd-scaling/reproduction --output .build/ndd-scaling/gallery
```

Use `--repeats 5` for repeated measurements, or `--benchmark nqueens --instance 8 14` to select a subset. With an existing prepared tree, use `--prepared .build/ndd-performance` and the same CUDA build.

## Repository layout

- [suite/ndd_scaling.py](suite/ndd_scaling.py) defines the scale matrix and backend configurations.
- [scripts/run_ndd_scaling.py](scripts/run_ndd_scaling.py) measures the matrix. [scripts/publish_ndd_scaling.py](scripts/publish_ndd_scaling.py) produces the static plots and standalone explorer.
- [benchmarks/](benchmarks/) and [backends/](backends/) provide the workload inputs and CPU adapters. [experiments/ndd-gpu/](experiments/ndd-gpu/) contains the CUDA implementation and development harnesses.
- [results/](results/) contains this branch’s comparison. [GPU development diagnostics](results/diagnostics/ndd-gpu-resident/) preserve the measurements behind the tuning choices.
