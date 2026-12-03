#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../../.."
out=.build/ndd-gpu/resident
lib=${PNDD_NATIVE_LIBDIR:-"$PWD/.build/ndd-gpu/engine-native/pndd"}
mkdir -p "$out"
"${CXX:-c++}" -O2 -std=c++17 -Wall -Wextra experiments/ndd-gpu/resident/cpu_control.cpp \
    -Ilibraries/ndd-parallel/native/include -L"$lib" "-Wl,-rpath,$lib" -lpnddjni -o "$out/cpu_control"
if [[ ${1:-} == --build-queries ]]; then exit; fi
echo 'backend,workers,queries_wall_ms'
for ((i=0; i<5; ++i)); do
    for mode in BDD BITSET; do
        for workers in 1 6; do "$out/cpu_control" "$mode" "$workers"; done
    done
done
