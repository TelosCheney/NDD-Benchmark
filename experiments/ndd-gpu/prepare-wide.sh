#!/usr/bin/env bash
# Build isolated JNI libraries and Java classes for the wide Tic-Tac-Toe comparison.
set -euo pipefail

cd "$(dirname "$0")/../.."
root=$PWD
src="$root/experiments/ndd-gpu"
build=${1:-.build/ndd-gpu}
mkdir -p "$build"
build=$(cd "$build" && pwd)
if [[ -z ${JAVA_HOME:-} ]]; then
    javac=$(command -v javac)
    JAVA_HOME=$(dirname "$(dirname "$(readlink -f "$javac")")")
fi
jobs=${NDD_GPU_BUILD_JOBS:-6}

common=(-DCMAKE_BUILD_TYPE=Release "-DJAVA_HOME=$JAVA_HOME" -DNDD_GPU_NODE_PEAK=ON)
if [[ -n ${NDD_GPU_SYLVAN_SOURCE:-} ]]; then
    common+=("-DPNDD_SYLVAN_SOURCE=$NDD_GPU_SYLVAN_SOURCE")
fi
if [[ -n ${NDD_GPU_LACE_SOURCE:-} ]]; then
    common+=("-DFETCHCONTENT_SOURCE_DIR_LACE=$NDD_GPU_LACE_SOURCE")
fi
sdk=()
if [[ -n ${NDD_CUDA_INCLUDE:-} ]]; then
    sdk+=("-DNDD_CUDA_INCLUDE=$NDD_CUDA_INCLUDE")
fi
if [[ -n ${NDD_NVRTC_INCLUDE:-} ]]; then
    sdk+=("-DNDD_NVRTC_INCLUDE=$NDD_NVRTC_INCLUDE")
fi

cmake -S backends/native/ndd-parallel -B "$build/engine-peak" "${common[@]}" \
    -DBUILD_TESTING=OFF -DNDD_GPU_EXPERIMENT=OFF
cmake --build "$build/engine-peak" -j "$jobs" --target pnddjni

cmake -S backends/native/ndd-parallel -B "$build/engine-wide" "${common[@]}" "${sdk[@]}" \
    -DBUILD_TESTING=ON -DNDD_GPU_EXPERIMENT=ON -DNDD_GPU_WIDE_BITS=ON
cmake --build "$build/engine-wide" -j "$jobs" --target pnddjni ndd_cuda_smoke ndd_frontier_test

cmake -S suite/native -B "$build/ttt" -DCMAKE_BUILD_TYPE=Release "-DJAVA_HOME=$JAVA_HOME" \
    -DNDD_JAVA=ON -DNDD_WORKLOADS=tic-tac-toe
cmake --build "$build/ttt" -j "$jobs" --target java_tic-tac-toe

java="$root/libraries/ndd-parallel/src/main/java/org/ants/jndd/parallel"
mkdir -p "$build/java/NDD-Parallel" "$build/java/NDD-Parallel-wide" "$build/java/wide-src"
patch --batch --fuzz=0 --silent --output=- "$java/ParallelNDD.java" "$src/wide-java.patch" \
    > "$build/java/wide-src/ParallelNDD.java"
shared=(backends/java/Bridge.java backends/java/JavaBackend.java backends/java/ParallelNddBackend.java
        "$java/ParallelNDDConfig.java" "$java/NDDNode.java")
"$JAVA_HOME/bin/javac" --release 8 -d "$build/java/NDD-Parallel" \
    "${shared[@]}" "$java/ParallelNDD.java"
"$JAVA_HOME/bin/javac" --release 8 -d "$build/java/NDD-Parallel-wide" \
    "${shared[@]}" "$build/java/wide-src/ParallelNDD.java"
