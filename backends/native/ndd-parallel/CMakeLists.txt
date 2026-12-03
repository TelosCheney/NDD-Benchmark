cmake_minimum_required(VERSION 3.23)
project(ndd_parallel_benchmarks LANGUAGES C CXX)

get_filename_component(SUITE_ROOT "${CMAKE_CURRENT_SOURCE_DIR}/../../.." ABSOLUTE)
set(NDD_PARALLEL_SOURCE "${SUITE_ROOT}/libraries/ndd-parallel" CACHE PATH "Parallel NDD checkout")
add_subdirectory("${NDD_PARALLEL_SOURCE}/native" pndd)

# Keep the pinned upstream checkout intact while building the benchmark engine
# with enough single-bit fields for the 6,144-pair QBF instances.
file(READ "${NDD_PARALLEL_SOURCE}/native/include/pndd.h" PNDD_BENCHMARK_HEADER)
string(REGEX REPLACE "#define PNDD_MAX_FIELDS [0-9]+" "#define PNDD_MAX_FIELDS 16384"
  PNDD_BENCHMARK_HEADER "${PNDD_BENCHMARK_HEADER}")
file(CONFIGURE OUTPUT "${CMAKE_CURRENT_BINARY_DIR}/benchmark-include/pndd.h"
  CONTENT "${PNDD_BENCHMARK_HEADER}" @ONLY)
target_include_directories(pndd BEFORE PUBLIC "${CMAKE_CURRENT_BINARY_DIR}/benchmark-include")

add_executable(ndd_parallel_queens "${SUITE_ROOT}/benchmarks/nqueens/src/ndd-parallel/nqueens.c")
target_link_libraries(ndd_parallel_queens PRIVATE pndd)

option(NDD_GPU_EXPERIMENT "Build the experimental CPU/CUDA BITSET AND" OFF)
option(NDD_GPU_NODE_PEAK "Record the peak number of live NDD nodes" OFF)
if(NDD_GPU_EXPERIMENT OR NDD_GPU_NODE_PEAK)
  set(WARPDD_NDD_SOURCE "${SUITE_ROOT}/libraries/warpdd/ndd-gpu" CACHE PATH "WarpDD NDD sources")
  if(NOT EXISTS "${WARPDD_NDD_SOURCE}/CMakeLists.txt")
    message(FATAL_ERROR "Initialize libraries/warpdd or set WARPDD_NDD_SOURCE to a WarpDD NDD source directory")
  endif()
  add_subdirectory("${WARPDD_NDD_SOURCE}" ndd-gpu)
endif()
