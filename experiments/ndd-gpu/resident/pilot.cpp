// Runs one resident Apply chain, then independently checks every returned prefix count.
#include <cuda.h>
#include <nvrtc.h>
#include <algorithm>
#include <array>
#include <chrono>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>
#include <string>
#include <vector>

using Clock = std::chrono::steady_clock;
using Count = unsigned long long;

static void check(CUresult status)
{
    if (status == CUDA_SUCCESS) return;
    const char* message = nullptr;
    cuGetErrorString(status, &message);
    throw std::runtime_error(message ? message : "CUDA driver error");
}

static void check(nvrtcResult status)
{
    if (status != NVRTC_SUCCESS) throw std::runtime_error(nvrtcGetErrorString(status));
}

static double milliseconds(Clock::time_point start, Clock::time_point end)
{
    return std::chrono::duration<double, std::milli>(end - start).count();
}

// Count the first violated constraint for each assignment, then obtain all prefix counts.
static std::vector<Count> oracle(unsigned n, const std::vector<unsigned>& ops)
{
    const unsigned steps = ops.size() / 2;
    std::vector<Count> failures(steps + 1), cells(n*n);
    for (unsigned assignment = 0; assignment < (1u << (3*n)); ++assignment) {
        unsigned k = 0;
        for (; k < steps; ++k) {
            unsigned i = ops[2*k], j = ops[2*k+1];
            unsigned a = (assignment >> (3*i)) & 7, b = (assignment >> (3*j)) & 7;
            if (i == j ? a >= n : a < n && b < n && (a == b || std::abs(int(a)-int(b)) == int(j-i)))
                break;
        }
        ++failures[k];
        if (k == steps) {
            for (unsigned row = 0; row < n; ++row)
                ++cells[row*n + ((assignment >> (3*row)) & 7)];
        }
    }
    for (unsigned k = steps; k > 0; --k) failures[k-1] += failures[k];
    std::vector<Count> expected(failures.begin() + 1, failures.end());
    expected.insert(expected.end(), cells.begin(), cells.end());
    return expected;
}

int main(int argc, char** argv) try {
    if (argc != 3) throw std::runtime_error("usage: pilot and_chain.cu N  (4..8)");
    unsigned n = std::stoul(argv[2]);
    if (n < 4 || n > 8) throw std::runtime_error("pilot supports N=4..8");
    auto start = Clock::now();
    std::vector<unsigned> commands;
    for (unsigned i = 0; i < n; ++i) commands.insert(commands.end(), {i,i});
    for (unsigned i = 0; i < n; ++i)
        for (unsigned j = i+1; j < n; ++j) commands.insert(commands.end(), {i,j});
    unsigned steps = commands.size() / 2;
    const auto fold_commands = commands;
    unsigned queries = n*n;
    for (unsigned row = 0; row < n; ++row)
        for (unsigned col = 0; col < n; ++col) commands.insert(commands.end(), {row,col});
    std::vector<Count> report(steps+2 + queries+2);
    std::ifstream file(argv[1]);
    if (!file) throw std::runtime_error("cannot open CUDA source");
    std::string source{std::istreambuf_iterator<char>(file), {}};
    check(cuInit(0));
    CUdevice device;
    CUcontext context;
    check(cuDeviceGet(&device, 0));
    int major, minor;
    check(cuDeviceGetAttribute(&major, CU_DEVICE_ATTRIBUTE_COMPUTE_CAPABILITY_MAJOR, device));
    check(cuDeviceGetAttribute(&minor, CU_DEVICE_ATTRIBUTE_COMPUTE_CAPABILITY_MINOR, device));
    check(cuDevicePrimaryCtxRetain(&context, device));
    check(cuCtxSetCurrent(context));
    nvrtcProgram program;
    check(nvrtcCreateProgram(&program, source.c_str(), "and_chain.cu", 0, nullptr, nullptr));
    std::string arch = "--gpu-architecture=compute_" + std::to_string(major) + std::to_string(minor);
    const bool profiling = std::getenv("NDD_RESIDENT_PROFILE") != nullptr;
    const char* options[] = {arch.c_str(), "--std=c++14", "-DNDD_RESIDENT_PROFILE=1"};
    auto status = nvrtcCompileProgram(program, profiling ? 3 : 2, options);
    if (status != NVRTC_SUCCESS) {
        size_t length;
        check(nvrtcGetProgramLogSize(program, &length));
        std::vector<char> log(length);
        check(nvrtcGetProgramLog(program, log.data()));
        std::cerr << log.data();
        check(status);
    }
    size_t length;
    check(nvrtcGetPTXSize(program, &length));
    std::vector<char> ptx(length);
    check(nvrtcGetPTX(program, ptx.data()));
    check(nvrtcDestroyProgram(&program));
    CUmodule module;
    CUfunction entry;
    check(cuModuleLoadData(&module, ptx.data()));
    check(cuModuleGetFunction(&entry, module, "and_chain"));
    CUdeviceptr input, output;
    const auto input_bytes = commands.size() * sizeof(unsigned);
    const auto output_bytes = report.size() * sizeof(Count);
    check(cuMemAlloc(&input, input_bytes));
    check(cuMemAlloc(&output, output_bytes));
    CUevent start_event, base_event, queries_event;
    check(cuEventCreate(&start_event, 0));
    check(cuEventCreate(&base_event, 0));
    check(cuEventCreate(&queries_event, 0));
    auto prepared = Clock::now();
    check(cuMemcpyHtoD(input, commands.data(), input_bytes));
    check(cuEventRecord(start_event, nullptr));
    unsigned query_mode = 0;
    void* args[] = {&n, &steps, &input, &output, &query_mode};
    check(cuLaunchKernel(entry, 1,1,1, 128,1,1, 0, nullptr, args, nullptr));
    check(cuEventRecord(base_event, nullptr));
    CUdeviceptr query_input = input + steps * 2 * sizeof(unsigned);
    CUdeviceptr query_output = output + (steps+2) * sizeof(Count);
    query_mode = 1;
    void* query_args[] = {&n, &queries, &query_input, &query_output, &query_mode};
    check(cuLaunchKernel(entry, 1,1,1, 128,1,1, 0, nullptr, query_args, nullptr));
    check(cuEventRecord(queries_event, nullptr));
    check(cuMemcpyDtoH(report.data(), output, output_bytes)); // Only host wait in the submitted chain.
    auto finished = Clock::now();
    float base_ms, queries_ms;
    check(cuEventElapsedTime(&base_ms, start_event, base_event));
    check(cuEventElapsedTime(&queries_ms, base_event, queries_event));
    if (profiling) {
        CUdeviceptr data;
        size_t bytes;
        check(cuModuleGetGlobal(&data, &bytes, module, "chain_profile"));
        constexpr unsigned fields = 8, counters = 9;
        std::array<Count, 2 * fields * counters> profile;
        if (bytes != sizeof(profile)) throw std::runtime_error("unexpected profile structure");
        check(cuMemcpyDtoH(profile.data(), data, bytes));
        std::cerr << "n,phase,field,active_blocks,busy_rounds,unresolved_pairs,peak_unresolved,expand_cycles,"
                     "pair_dedup_cycles,label_merge_cycles,count_cycles,unique_cycles,intern_calls\n";
        for (unsigned phase = 0; phase < 2; ++phase) for (unsigned f = 0; f < n; ++f) {
            size_t offset = (phase * fields + f) * counters;
            std::cerr << n << ',' << (phase ? "queries" : "chain") << ',' << f << ',' << (profile[offset] != 0);
            for (unsigned i = 0; i < counters; ++i) std::cerr << ',' << profile[offset + i];
            std::cerr << '\n';
        }
    }
    check(cuEventDestroy(start_event));
    check(cuEventDestroy(base_event));
    check(cuEventDestroy(queries_event));
    check(cuMemFree(input));
    check(cuMemFree(output));
    check(cuModuleUnload(module));
    check(cuCtxSetCurrent(nullptr));
    check(cuDevicePrimaryCtxRelease(device));
    if (report[steps]) throw std::runtime_error("resident arena exhausted, code " + std::to_string(report[steps]));
    if (report[steps+2+queries]) throw std::runtime_error("query arena exhausted");
    auto expected = oracle(n, fold_commands);
    for (unsigned k = 0; k < steps; ++k) {
        if (report[k] != expected[k])
            throw std::runtime_error("wrong count at step " + std::to_string(k+1) + ": "
                                     + std::to_string(report[k]) + " vs " + std::to_string(expected[k]));
    }
    for (unsigned i = 0; i < queries; ++i) {
        if (report[steps+2+i] != expected[steps+i]) throw std::runtime_error("wrong cell count");
    }
    constexpr std::array<unsigned,5> answers{2,10,4,40,92};
    if (report[steps-1] != answers[n-4]) throw std::runtime_error("wrong final answer");
    std::cout << n << ',' << steps << ',' << queries << ',' << report[steps-1] << ',' << report[steps+1] << ',' << report.back() << ','
              << input_bytes << ',' << output_bytes << ',' << milliseconds(start, prepared) << ','
              << milliseconds(prepared, finished) << ',' << base_ms << ',' << queries_ms << '\n';
    return 0;
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
