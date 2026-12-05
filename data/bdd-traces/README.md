# Fixed-order BDD traces

The research runner shares raw inputs, a variable order and observable roots across CUDD, Sylvan, OxiDD and the WarpDD CUDA paths. The manifest includes the logical domain, SHA-256 of each input and optional current/next-state pairs. Variables in the declared domain may be absent from every input. Counts cover the declared domain unless an observation narrows it explicitly.

The loader accepts lib-bdd files with a terminal tag of 65535 and files produced by this benchmark's model exporters with a terminal tag just beyond the variable range. It checks terminal records, ordering, child indexes, root reachability and file length. Exported files use the 65535 tag. The result checker counts with Python integers and reimports roots into a fresh CUDD manager for XOR. A mismatch retains a satisfying assignment. The oracle runs after timing.

## Reproduce

Build the CPU trace adapter targets in the existing native benchmark build trees. The commands below use the benchmark container for those trees.

```bash
for backend in cudd sylvan oxidd; do
  scripts/container cmake --build ".build/native-benchmarks-$backend" --target "${backend}_bdd_trace"
done

warp=/absolute/path/to/WarpDD
bench=$PWD
export NDD_BENCHMARK_ROOT="$bench"
export PNDD_NATIVE_LIBDIR="$bench/.build/ndd-gpu/engine-native/pndd"
export NDD_GPU_MULTIBLOCK_BUILD_DIR="$warp/.build/bdd-trace-engine"
bash "$warp/ndd-gpu/resident/multiblock/build.sh"

python3 scripts/run_bdd_trace.py data/bdd-traces/apply-60.json \
  cudd sylvan oxidd gpu1 gpu8 robdd-plain robdd-complemented \
  --gpu-build "$NDD_GPU_MULTIBLOCK_BUILD_DIR" --repeats 3 \
  --output .build/bdd-apply60

python3 scripts/run_bdd_trace.py data/bdd-traces/apply-60.json \
  pndd-bdd pndd-bitset gpu4 --field-width 4 \
  --gpu-build "$NDD_GPU_MULTIBLOCK_BUILD_DIR" --repeats 3 \
  --output .build/bdd-apply60-field4
```

For a new CPU build tree, configure `suite/native` with CMake in Release mode and enable the desired `CUDD`, `SYLVAN` or `OXIDD` option. Use one `native-benchmarks-<backend>` subdirectory per backend under `--cpu-root`. Initialize the repository's library submodules before building. See the benchmark [build documentation](../../README.md#reproduce) for CUDA headers, NVRTC, PNDD and local input generation.

```bash
python3 scripts/build_bdd_trace.py life 1 2 .build/bdd-life-input
python3 scripts/build_bdd_trace.py pnml \
  data/local/mcnet/GPUForwardProgress/GPUForwardProgress/PT/gpufp_04_a.pnml \
  .build/bdd-gpufp-input --source 'MCC 2024 GPUForwardProgress-PT-04a'

python3 scripts/run_bdd_trace.py .build/bdd-gpufp-input/manifest.json \
  cudd sylvan oxidd gpu1 robdd-plain robdd-complemented \
  --gpu-build "$NDD_GPU_MULTIBLOCK_BUILD_DIR" --output .build/bdd-gpufp

python3 scripts/build_bdd_trace.py batch .build/bdd-batch-input
for size in 1 4 16 64; do
  python3 scripts/run_bdd_trace.py .build/bdd-batch-input/manifest.json \
    cudd sylvan robdd-plain robdd-complemented --batch-size "$size" \
    --gpu-build "$NDD_GPU_MULTIBLOCK_BUILD_DIR" --repeats 3 \
    --output ".build/bdd-batch-$size"
done

python3 scripts/run_bdd_trace.py data/bdd-traces/apply-60.json \
  cudd sylvan oxidd robdd-plain robdd-complemented --resident-repeats 20 \
  --gpu-build "$NDD_GPU_MULTIBLOCK_BUILD_DIR" --output .build/bdd-resident-60
```

The PNML generator accepts ordinary single-page P/T nets with unit-weight arcs and checks 1-safety over the explored state space. It uses each input's initial marking, constructs an interleaved relation with explicit frame conditions and saves the BFS frontier for every round. The trace observes the terminating empty frontier, the final reachable set and reachable deadlocks.

```bash
python3 scripts/build_bdd_trace.py pnml-boundary \
  .build/bdd-gpufp-input/manifest.json .build/bdd-gpufp-boundary \
  --cudd .build/native-benchmarks-cudd/src/cudd_bdd_trace
```

The boundary version imports the preconstructed transition relation and the initial marking. It runs the complete image sequence and compares the final reached and deadlock functions against the explicit BFS outside the timed process. CPU and G1 traces with an import prefix and a final export suffix save the compute and export wall intervals in `boundary.csv`.

## Operations and results

- The CPU BDD adapters support import, literals, constants, AND/OR/XOR/difference, NOT, EXISTS, fused AndAbstract, simultaneous substitution, retain/release and observations. OxiDD uses plain BDDs.
- `gpu1` uses the existing resident engine with one field per variable. It lowers quantification to ordered single-variable projections and supports disjoint source and target sets for substitution. `gpu4` and `gpu8` support imported AND/OR. GPU import diagnostics include parsing, re-encoding, upload, setup and export times.
- `robdd-plain` and `robdd-complemented` use stable root slots and native GPU Apply. Host traversal coordinates the fused and separate abstraction reference, substitution and command-boundary collection. Device scheduling supports `--schedule grid` and `--schedule staged`. In grid mode, `--narrow-cutoff N` processes layers of at most N pending pairs with one block. `--batch-size` combines adjacent binary operations whose operands are available before submission.
- `--separate-abstraction` runs AND and EXISTS as separate commands for all backends. `--gc-interval N` collects between G1 trace operations at intervals of N instructions. `--gc-retry` collects and retries once after node or table exhaustion. `collections.csv` records the pause, staging bytes, reclaimed bytes and live roots of each collection.
- `--resident-repeats N` imports once, writes three warmup cycles followed by N same-input Apply cycles, and verifies the final outputs. It saves the sum of Apply submission-to-result intervals per cycle in `resident.csv`. Each backend retains its own computation cache. The first cycle is listed as a warmup sample.
- `pndd-bdd` and `pndd-bitset` use one worker and the same one- or four-bit fields. Their import builds through the public PNDD API. Their wall time includes this construction. Use the per-operation files for Apply timing. Terminal-inclusive outer-node counts, reachable edges and manager label counts are available in the inspection logs.
- The runner writes `attempts.csv` as processes finish and `attempts.verified.csv` after checking. It also saves per-operation and memory CSVs, the input manifest, byte hashes, build configuration and stdout/stderr. `--diagnostic` saves layers in the individual run directory. Select staged scheduling when requesting G0 layer diagnostics.

The checked-in manifests refer to local data generated by the existing benchmark workflows. The PNML source and data catalog record provenance. The FMCAD archive and matching pair list are published together by the authors. [Dataset manifest](../manifest.json) · [FMCAD artifact](https://zenodo.org/records/7958052)

To prepare published FMCAD conjunction cases, extract the 1M archive and pass its headerless pair table with the original graph filenames. The converter validates the table checksum and reports missing members. Author table rows are one-based. Pairs that reuse graph files share a connected component in the inventory.

```bash
python3 scripts/build_fmcad_traces.py benchmarks-1M.tsv bdd-1M-pruned .build/fmcad-traces \
  --rows 1 4 12 24 30 60 90 120 180 240 300 360 400 424
python3 scripts/run_bdd_trace.py .build/fmcad-traces/fmcad-1m-001.json \
  cudd sylvan oxidd gpu1 robdd-complemented --compact-support --large-arena \
  --gpu-build "$NDD_GPU_MULTIBLOCK_BUILD_DIR" --repeats 5
```

Support compaction omits unused variable levels from the backend input order and preserves the declared domain for exact counting. The runner records both orders.

```bash
python3 scripts/build_fmcad_traces.py benchmarks-1M.tsv bdd-1M-pruned .build/fmcad-all \
  --rows $(seq 1 424)
python3 scripts/run_fmcad_sweep.py .build/fmcad-all .build/fmcad-sweep \
  --gpu-build "$NDD_GPU_MULTIBLOCK_BUILD_DIR" --timeout 4
python3 scripts/summarize_fmcad_sweep.py .build/fmcad-sweep

python3 scripts/build_fmcad_traces.py benchmarks-1M.tsv bdd-1M-pruned .build/fmcad-partition \
  --rows 240 300 331 355 360 --partition
```

The sweep saves the frozen configuration, per-backend phase times and failure causes for all pairs. It compares times only where all four backends verify. The partition fixtures consume the intersection in both subsequent differences and observe the three Boolean set classes at the end of each run.

```bash
python3 scripts/run_bdd_trace.py .build/fmcad-partition/fmcad-1m-360-partition.json \
  cudd sylvan oxidd robdd-complemented --compact-support --large-arena --repeats 5 \
  --parallel-import --dense-export --hashed-export --gpu-build "$NDD_GPU_MULTIBLOCK_BUILD_DIR"
```

These options enable cooperative import and dense edge indexing in the ROBDD backend and hash-based export indexing in the native CPU backends. Both export paths buffer writes to the same lib-bdd format.
