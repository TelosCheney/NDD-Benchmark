// Compare one CTA and a grid of CTAs on the same resident N=8 query workload.
#include "query_workload.h"
#include <cuda.h>
#include <nvrtc.h>
#include <algorithm>
#include <array>
#include <chrono>
#include <fstream>
#include <iostream>
#include <iterator>

using Count = unsigned long long;
using Clock = std::chrono::steady_clock;

struct BatchMeta {
    unsigned unique, hits, duplicates, error, arena_nodes, reachable, blocks, cached;
    unsigned publish_candidates, publish_new;
};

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

static double elapsed(Clock::time_point start)
{
    return std::chrono::duration<double, std::milli>(Clock::now() - start).count();
}

template <class T> struct Buffer {
    CUdeviceptr address{};
    explicit Buffer(size_t count) { check(cuMemAlloc(&address, count * sizeof(T))); }
    void reset() {
        if (address) cuMemFree(address);
        address = 0;
    }
    ~Buffer() { reset(); }
    Buffer(const Buffer&) = delete;
    Buffer& operator=(const Buffer&) = delete;
};

struct Session {
    CUdevice device{};
    CUcontext context{};
    CUmodule module{};
    int driver_version{}, nvrtc_major{}, nvrtc_minor{};

    Session() {
        check(cuInit(0));
        check(cuDeviceGet(&device, 0));
        check(cuDevicePrimaryCtxRetain(&context, device));
        check(cuCtxSetCurrent(context));
    }
    void close() {
        if (!context) return;
        if (module) cuModuleUnload(module);
        cuCtxSetCurrent(nullptr);
        cuDevicePrimaryCtxRelease(device);
        context = nullptr;
    }
    ~Session() { close(); }
    void compile(const char* directory) {
        std::string source;
        for (auto name : {"and_chain.cu", "query_grid.cu"}) {
            std::ifstream file(std::string(directory) + "/" + name);
            if (!file) throw std::runtime_error(std::string("cannot open ") + name);
            source.append(std::istreambuf_iterator<char>(file), {});
            source += '\n';
        }
        int major, minor;
        check(cuDeviceGetAttribute(&major, CU_DEVICE_ATTRIBUTE_COMPUTE_CAPABILITY_MAJOR, device));
        check(cuDeviceGetAttribute(&minor, CU_DEVICE_ATTRIBUTE_COMPUTE_CAPABILITY_MINOR, device));
        check(cuDriverGetVersion(&driver_version));
        check(nvrtcVersion(&nvrtc_major, &nvrtc_minor));
        nvrtcProgram program;
        check(nvrtcCreateProgram(&program, source.c_str(), "resident_queries.cu", 0, nullptr, nullptr));
        std::string architecture = "--gpu-architecture=compute_" + std::to_string(major) + std::to_string(minor);
        const char* options[] = {architecture.c_str(), "--std=c++14", "-DNDD_RESIDENT_COLLISIONS=1"};
        unsigned option_count = std::getenv("NDD_RESIDENT_COLLISIONS") ? 3 : 2;
        auto status = nvrtcCompileProgram(program, option_count, options);
        if (status != NVRTC_SUCCESS) {
            size_t length;
            check(nvrtcGetProgramLogSize(program, &length));
            std::vector<char> log(length);
            check(nvrtcGetProgramLog(program, log.data()));
            std::cerr << log.data();
            nvrtcDestroyProgram(&program);
            check(status);
        }
        size_t length;
        check(nvrtcGetPTXSize(program, &length));
        std::vector<char> ptx(length);
        check(nvrtcGetPTX(program, ptx.data()));
        check(nvrtcDestroyProgram(&program));
        check(cuModuleLoadData(&module, ptx.data()));
    }
    CUfunction kernel(const char* name) {
        CUfunction fn;
        check(cuModuleGetFunction(&fn, module, name));
        return fn;
    }
    size_t bytes(const char* name, CUdeviceptr* location = nullptr) {
        CUdeviceptr address;
        size_t size;
        check(cuModuleGetGlobal(&address, &size, module, name));
        if (location) *location = address;
        return size;
    }
};

struct Event {
    CUevent handle{};
    Event() { check(cuEventCreate(&handle, 0)); }
    void reset() {
        if (handle) cuEventDestroy(handle);
        handle = nullptr;
    }
    ~Event() { reset(); }
    void mark() { check(cuEventRecord(handle, nullptr)); }
    float after(const Event& start) const {
        float ms;
        check(cuEventElapsedTime(&ms, start.handle, handle));
        return ms;
    }
};

static void launch(CUfunction fn, unsigned blocks, unsigned lanes, void** args = nullptr)
{
    check(cuLaunchKernel(fn, blocks, 1, 1, lanes, 1, 1, 0, nullptr, args, nullptr));
}

struct BatchRow {
    BatchMeta meta{};
    std::array<Count,64> counts{};
    double wall_ms;
    float plan_ms, apply_ms, mark_ms, publish_ms, collect_ms;
};

int main(int argc, char** argv) try {
    auto session_start = Clock::now();
    if (argc != 5 && argc != 6)
        throw std::runtime_error("usage: query_bench source_dir 1|8|32|64|reuse one|grid local|publish|parallel [retransfer]");
    auto batches = query_workload(argv[2]);
    std::string topology = argv[3], mode = argv[4];
    if ((topology != "one" && topology != "grid") || (mode != "local" && mode != "publish" && mode != "parallel"))
        throw std::runtime_error("unknown query mode");
    bool retransfer = argc == 6 && std::string(argv[5]) == "retransfer";
    if (argc == 6 && (!retransfer || mode != "local"))
        throw std::runtime_error("retransfer only supports local queries");
    unsigned publish = mode != "local";
    Session cuda;
    cuda.compile(argv[1]);
    const auto and_chain = cuda.kernel("and_chain"), prepare = cuda.kernel("prepare_query_graph");
    const auto plan = cuda.kernel("plan_queries"), apply = cuda.kernel("apply_queries");
    const auto mark = cuda.kernel("mark_publication");
    const auto merge = cuda.kernel(mode == "parallel" ? "publish_parallel" : "publish_queries");
    const auto collect = cuda.kernel("collect_queries");
    const auto verify = cuda.kernel("verify_queries"), select = cuda.kernel("select_published");
    size_t static_bytes = 0;
    for (auto name : {"nodes", "unique_nodes", "node_count", "error_code", "pair_keys", "result", "children",
                      "work", "used", "constraints", "base_root", "graph", "local_nodes", "local_result",
                      "public_id", "roots", "published", "ready", "public_ready", "requests", "metrics", "publish_count",
                      "publish_work", "publish_keys", "publish_alias", "publish_created", "start_nodes"})
        static_bytes += cuda.bytes(name);

    unsigned fields = Board, query_mode = 0;
    std::vector<unsigned> commands;
    for (unsigned i = 0; i < fields; ++i) commands.insert(commands.end(), {i,i});
    for (unsigned i = 0; i < fields; ++i)
        for (unsigned j = i+1; j < fields; ++j) commands.insert(commands.end(), {i,j});
    unsigned steps = commands.size() / 2;
    Buffer<unsigned> command(commands.size()), input(64), placements(92), failures(1);
    Buffer<Count> prefix(steps+2), counts(64);
    Buffer<BatchMeta> batch_meta(1);
    Event submitted, planned, applied, marked, merged, collected;
    double setup_ms = elapsed(session_start);
    auto base_start = Clock::now();
    check(cuMemcpyHtoD(command.address, commands.data(), commands.size() * sizeof(unsigned)));
    void* chain_args[] = {&fields, &steps, &command.address, &prefix.address, &query_mode};
    launch(and_chain, 1, 128, chain_args);
    void* prepare_args[]{&fields};
    launch(prepare, 1, 1, prepare_args);
    check(cuCtxSynchronize());
    double base_ms = elapsed(base_start);
    CUdeviceptr arena{};
    std::vector<char> snapshot;
    if (retransfer) {
        CUdeviceptr counter;
        cuda.bytes("node_count", &counter);
        unsigned used;
        check(cuMemcpyDtoH(&used, counter, sizeof(used)));
        auto arena_bytes = cuda.bytes("nodes", &arena);
        unsigned capacity = 1u << 16;
        if (used > capacity) throw std::runtime_error("invalid base arena size");
        snapshot.resize(used * (arena_bytes / capacity));
        check(cuMemcpyDtoH(snapshot.data(), arena, snapshot.size()));
    }
    std::vector<BatchRow> rows;
    for (const auto& batch : batches) {
        unsigned count = batch.keys.size(), blocks = topology == "one" ? 1 : count;
        BatchRow row{};
        auto started = Clock::now();
        if (retransfer) check(cuMemcpyHtoD(arena, snapshot.data(), snapshot.size()));
        check(cuMemcpyHtoD(input.address, batch.keys.data(), count * sizeof(unsigned)));
        submitted.mark();
        void* plan_args[]{&input.address, &count};
        launch(plan, 1, 1, plan_args);
        planned.mark();
        launch(apply, blocks, 64);
        applied.mark();
        if (publish) launch(mark, count, 1, plan_args);
        marked.mark();
        if (publish) {
            void* merge_args[]{&input.address, &count, &fields};
            launch(merge, 1, mode == "parallel" ? 128 : 1, merge_args);
        }
        merged.mark();
        void* collect_args[]{&input.address, &count, &blocks, &publish, &counts.address, &batch_meta.address};
        launch(collect, 1, 64, collect_args);
        collected.mark();
        check(cuMemcpyDtoH(row.counts.data(), counts.address, count * sizeof(Count)));
        check(cuMemcpyDtoH(&row.meta, batch_meta.address, sizeof(row.meta)));
        row.wall_ms = elapsed(started);
        if (row.meta.error) throw std::runtime_error("device query failed: " + std::to_string(row.meta.error));
        row.plan_ms = planned.after(submitted);
        row.apply_ms = applied.after(planned);
        row.mark_ms = publish ? marked.after(applied) : 0;
        row.publish_ms = publish ? merged.after(marked) : 0;
        row.collect_ms = collected.after(merged);
        rows.push_back(row);
    }
    double session_ms = elapsed(session_start);

    std::array<Count,2> base{};
    check(cuMemcpyDtoH(base.data(), prefix.address + (steps-1)*sizeof(Count), sizeof(base)));
    auto queens = queen_placements();
    if (queens.size() != 92 || base[0] != queens.size() || base[1]) throw std::runtime_error("wrong base graph");
    std::array<bool,64> seen{};
    for (size_t i=0; i<batches.size(); ++i) {
        std::array<bool,64> in_batch{};
        unsigned expected_unique = 0, expected_hits = 0, expected_duplicates = 0;
        for (size_t j=0; j<batches[i].keys.size(); ++j) {
            unsigned key = batches[i].keys[j];
            auto expected = std::count_if(queens.begin(), queens.end(), [key](unsigned q){ return has_queen(q,key); });
            if (rows[i].counts[j] != static_cast<Count>(expected)) throw std::runtime_error("wrong query count");
            if (in_batch[key]) ++expected_duplicates;
            else if (seen[key]) ++expected_hits;
            else ++expected_unique;
            in_batch[key] = true;
        }
        for (unsigned key=0; key<64; ++key) seen[key] = seen[key] || in_batch[key];
        const auto& m = rows[i].meta;
        if (m.unique != expected_unique || m.hits != expected_hits || m.duplicates != expected_duplicates)
            throw std::runtime_error("wrong device deduplication counters");
    }
    check(cuMemcpyHtoD(placements.address, queens.data(), queens.size() * sizeof(unsigned)));
    check(cuMemsetD32(failures.address, 0, 1));
    unsigned length = queens.size();
    void* verify_args[]{&placements.address, &length, &publish, &failures.address};
    launch(verify, 64, 128, verify_args);
    unsigned failures_found;
    check(cuMemcpyDtoH(&failures_found, failures.address, sizeof(failures_found)));
    if (failures_found) throw std::runtime_error("wrong query root membership");
    if (publish) {
        unsigned first = batches.front().keys.front(), second = (first + 17) % 64;
        void* select_args[]{&first};
        launch(select, 1, 1, select_args);
        unsigned instruction[]{second / Board, second % Board};
        check(cuMemcpyHtoD(command.address, instruction, sizeof(instruction)));
        steps = query_mode = 1;
        launch(and_chain, 1, 128, chain_args);
        check(cuMemcpyDtoH(base.data(), prefix.address, sizeof(base)));
        auto expected = std::count_if(queens.begin(), queens.end(), [=](unsigned q) {
            return has_queen(q, first) && has_queen(q, second);
        });
        if (base[1] || base[0] != static_cast<Count>(expected))
            throw std::runtime_error("published root failed a subsequent AND");
    }
    auto closing = Clock::now();
    for (auto* event : {&submitted, &planned, &applied, &marked, &merged, &collected}) event->reset();
    for (auto* buffer : {&command, &input, &placements, &failures}) buffer->reset();
    prefix.reset();
    counts.reset();
    batch_meta.reset();
    cuda.close();
    double cleanup_ms = elapsed(closing);
    size_t device_bytes = static_bytes + (commands.size() + 64 + 92 + 1) * sizeof(unsigned)
                        + (commands.size() / 2 + 2 + 64) * sizeof(Count) + sizeof(BatchMeta);
    for (size_t i=0; i<batches.size(); ++i) {
        const auto& r = rows[i];
        const auto& m = r.meta;
        std::cout << batches[i].name << ',' << batches[i].keys.size() << ','
                  << setup_ms << ',' << base_ms << ',' << session_ms << ',' << r.wall_ms << ','
                  << r.plan_ms << ',' << r.apply_ms << ',' << r.mark_ms << ',' << r.publish_ms << ',' << r.collect_ms << ','
                  << m.unique << ',' << m.hits << ',' << m.duplicates << ',' << m.blocks << ','
                  << m.cached << ',' << m.arena_nodes << ',' << m.reachable << ',' << static_bytes << ','
                  << m.publish_candidates << ',' << m.publish_new << ','
                  << snapshot.size() << ',' << device_bytes << ',' << cleanup_ms << ','
                  << cuda.driver_version << ',' << cuda.nvrtc_major << '.' << cuda.nvrtc_minor << '\n';
    }
    return 0;
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
