cmake_minimum_required(VERSION 3.23)
project(ndd_parallel_benchmarks LANGUAGES C CXX)

get_filename_component(SUITE_ROOT "${CMAKE_CURRENT_SOURCE_DIR}/../../.." ABSOLUTE)
set(NDD_PARALLEL_SOURCE "${SUITE_ROOT}/libraries/ndd-parallel" CACHE PATH "Parallel NDD checkout")
add_subdirectory("${NDD_PARALLEL_SOURCE}/native" pndd)

add_executable(ndd_parallel_queens "${SUITE_ROOT}/benchmarks/nqueens/src/ndd-parallel/nqueens.c")
target_link_libraries(ndd_parallel_queens PRIVATE pndd)

option(NDD_GPU_EXPERIMENT "Build the experimental CPU/CUDA BITSET AND" OFF)
option(NDD_GPU_NODE_PEAK "Record the peak number of live NDD nodes" OFF)
if(NDD_GPU_EXPERIMENT OR NDD_GPU_NODE_PEAK)
  add_subdirectory("${SUITE_ROOT}/experiments/ndd-gpu" ndd-gpu)
endif()
