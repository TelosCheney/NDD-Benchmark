#!/usr/bin/env bash
# Build the standalone experiment from a CUDA toolkit or the existing GPU CMake cache.
set -euo pipefail
cd "$(dirname "$0")/../../.."
src=experiments/ndd-gpu/resident
out=.build/ndd-gpu/resident
cache=.build/ndd-gpu/engine/CMakeCache.txt
cuda_inc=${NDD_CUDA_INCLUDE:-${CUDA_PATH:+$CUDA_PATH/include}}
rtc_inc=${NDD_NVRTC_INCLUDE:-${CUDA_PATH:+$CUDA_PATH/include}}
if [[ -f $cache ]]; then
    cuda_inc=${cuda_inc:-$(sed -n 's/^NDD_CUDA_INCLUDE:PATH=//p' "$cache")}
    rtc_inc=${rtc_inc:-$(sed -n 's/^NDD_NVRTC_INCLUDE:PATH=//p' "$cache")}
fi
: "${cuda_inc:?set NDD_CUDA_INCLUDE or CUDA_PATH}" "${rtc_inc:?set NDD_NVRTC_INCLUDE or CUDA_PATH}"
rtc_link=(-lnvrtc)
rtc=${NDD_GPU_NVRTC:-$rtc_inc/../lib/libnvrtc.so.12}
if [[ -f $rtc ]]; then rtc_link=("$rtc" "-Wl,-rpath,$(dirname "$rtc")"); fi
mkdir -p "$out"
if [[ ${1:-} == --build-queries ]]; then
    "${CXX:-c++}" -O2 -std=c++17 -Wall -Wextra "$src/query_bench.cpp" -I"$cuda_inc" -I"$rtc_inc" \
        -L/usr/lib/wsl/lib ${CUDA_PATH:+-L"$CUDA_PATH/lib64"} -lcuda "${rtc_link[@]}" -o "$out/query_bench"
    exit
fi
"${CXX:-c++}" -O2 -std=c++17 -Wall -Wextra "$src/pilot.cpp" -I"$cuda_inc" -I"$rtc_inc" \
    -L/usr/lib/wsl/lib ${CUDA_PATH:+-L"$CUDA_PATH/lib64"} -lcuda "${rtc_link[@]}" -o "$out/pilot"
if [[ $# == 0 ]]; then set -- 4 5 6 7 8; fi
echo 'n,verified_prefixes,verified_cell_queries,solutions,base_arena_nodes,final_arena_nodes,h2d_bytes,d2h_bytes,setup_ms,chain_and_transfers_ms,base_gpu_ms,queries_gpu_ms'
for n in "$@"; do "$out/pilot" "$src/and_chain.cu" "$n"; done
