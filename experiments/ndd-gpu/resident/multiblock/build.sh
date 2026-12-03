#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../../../.."
src=experiments/ndd-gpu/resident/multiblock
out=${NDD_GPU_MULTIBLOCK_BUILD_DIR:-.build/ndd-gpu/multiblock}
cache=.build/ndd-gpu/engine/CMakeCache.txt
cuda_inc=${NDD_CUDA_INCLUDE:-${CUDA_PATH:+$CUDA_PATH/include}}
rtc_inc=${NDD_NVRTC_INCLUDE:-${CUDA_PATH:+$CUDA_PATH/include}}
if [[ -f $cache ]]; then
    cuda_inc=${cuda_inc:-$(sed -n 's/^NDD_CUDA_INCLUDE:PATH=//p' "$cache")}
    rtc_inc=${rtc_inc:-$(sed -n 's/^NDD_NVRTC_INCLUDE:PATH=//p' "$cache")}
fi
: "${cuda_inc:?set NDD_CUDA_INCLUDE or CUDA_PATH}" "${rtc_inc:?set NDD_NVRTC_INCLUDE or CUDA_PATH}"
rtc=${NDD_GPU_NVRTC:-$rtc_inc/../lib/libnvrtc.so.12}
rtc_link=(-lnvrtc)
if [[ -f $rtc ]]; then rtc_link=("$rtc" "-Wl,-rpath,$(dirname "$rtc")"); fi
mkdir -p "$out"
build_host() {
    local binary=$1 lib=$2
    shift 2
    "${CXX:-c++}" -O3 -std=c++17 -Wall -Wextra "$@" "$src/bench.cpp" \
        -I"$cuda_inc" -I"$rtc_inc" -Isuite/native -Ilibraries/ndd-parallel/native/include -Ilibraries/pugixml/src \
        -L/usr/lib/wsl/lib ${CUDA_PATH:+-L"$CUDA_PATH/lib64"} -lcuda "${rtc_link[@]}" \
        -L"$lib" "-Wl,-rpath,$lib" -lpnddjni suite/native/common/{chrono,input,json}.cpp libraries/pugixml/src/pugixml.cpp -o "$out/$binary"
}
"${CXX:-c++}" -O3 -std=c++17 -Wall -Wextra "$src/label_probe.cpp" -I"$cuda_inc" -I"$rtc_inc" \
    -L/usr/lib/wsl/lib ${CUDA_PATH:+-L"$CUDA_PATH/lib64"} -lcuda "${rtc_link[@]}" -o "$out/label_probe"
build_host bench "${PNDD_NATIVE_LIBDIR:-$PWD/.build/ndd-gpu/engine-native/pndd}"
wide_lib=${PNDD_WIDE_LIBDIR:-$PWD/.build/ndd-gpu/engine-wide/pndd}
if [[ -f $wide_lib/libpnddjni.so ]]; then
    build_host bench-wide-reference "$wide_lib" -DPNDD_REFERENCE_WIDE=1
fi
device_include=${NDD_CUDA_DEVICE_INCLUDE:-$cuda_inc}
if [[ -f $device_include/crt/host_defines.h && -f $device_include/cooperative_groups.h ]]; then
    export NDD_CUDA_DEVICE_INCLUDE="$device_include"
else
    unset NDD_CUDA_DEVICE_INCLUDE
fi
"$out/bench" compile "$src" "$out/domain2.cubin" 2 | tee "$out/build-versions.txt"
"$out/bench" compile "$src" "$out/life2.cubin" 2 compact-binary | tee -a "$out/build-versions.txt"
"$out/bench" compile "$src" "$out/domain8.cubin" 8 | tee -a "$out/build-versions.txt"
"$out/bench" compile "$src" "$out/domain16.cubin" 16 | tee -a "$out/build-versions.txt"
"$out/bench" compile "$src" "$out/domain32.cubin" 32 | tee -a "$out/build-versions.txt"
"$out/bench" compile "$src" "$out/packed16.cubin" 16 packed | tee -a "$out/build-versions.txt"
"$out/bench" compile "$src" "$out/collide.cubin" 8 collide
"$out/bench" compile "$src" "$out/collide16.cubin" 16 collide | tee -a "$out/build-versions.txt"
"$out/bench" compile "$src" "$out/domain256.cubin" 256 | tee -a "$out/build-versions.txt"
"$out/bench" compile "$src" "$out/domain256-shared.cubin" 256 shared | tee -a "$out/build-versions.txt"
"$out/bench" compile "$src" "$out/domain256-sparse.cubin" 256 sparse | tee -a "$out/build-versions.txt"
"$out/bench" compile "$src" "$out/scale.cubin" 2 scale | tee -a "$out/build-versions.txt"
