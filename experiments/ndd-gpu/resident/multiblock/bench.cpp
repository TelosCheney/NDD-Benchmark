#include "layout.h"
#include "model_count.h"

#include <cuda.h>
#include <nvrtc.h>
#include "pndd.h"
#include <algorithm>
#include <array>
#include <chrono>
#include <cstddef>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <iterator>
#include <random>
#include <stdexcept>
#include <string>
#include <vector>

using Clock = std::chrono::steady_clock;

static void checked(CUresult status)
{
    if (status == CUDA_SUCCESS) return;
    const char* message = nullptr;
    cuGetErrorString(status, &message);
    throw std::runtime_error(message ? message : "CUDA driver error");
}

static void checked(nvrtcResult status)
{
    if (status != NVRTC_SUCCESS) throw std::runtime_error(nvrtcGetErrorString(status));
}

static std::string read_file(const std::string& path)
{
    std::ifstream in(path, std::ios::binary);
    if (!in) throw std::runtime_error("cannot open " + path);
    return {std::istreambuf_iterator<char>(in), {}};
}

static double ms(Clock::time_point start)
{
    return std::chrono::duration<double, std::milli>(Clock::now() - start).count();
}

static void compile(const std::string& source, const char* output, unsigned domain, const std::string& mode)
{
    if (domain != 2 && domain != 8 && domain != 16 && domain != 32 && domain != 256)
        throw std::runtime_error("domain must be 2, 8, 16, 32 or 256");
    checked(cuInit(0));
    CUdevice device;
    checked(cuDeviceGet(&device, 0));
    int major, minor;
    checked(cuDeviceGetAttribute(&major, CU_DEVICE_ATTRIBUTE_COMPUTE_CAPABILITY_MAJOR, device));
    checked(cuDeviceGetAttribute(&minor, CU_DEVICE_ATTRIBUTE_COMPUTE_CAPABILITY_MINOR, device));
    std::string arch = "--gpu-architecture=sm_" + std::to_string(major) + std::to_string(minor);
    std::string domains = "-DDOMAIN=" + std::to_string(domain);
    std::vector<const char*> options{arch.c_str(), domains.c_str(), "--std=c++14"};
    if (mode=="collide") options.push_back("-DFORCE_COLLISIONS=1");
    if (mode=="shared") options.push_back("-DLABEL_MODE=1");
    if (mode=="sparse") options.push_back("-DLABEL_MODE=2");
    if (mode=="compact-binary") options.push_back("-DCOMPACT_BINARY_NODES=1");
    std::string include;
    if (const char* cuda_include=std::getenv("NDD_CUDA_DEVICE_INCLUDE"); cuda_include && *cuda_include) {
        include=std::string("--include-path=")+cuda_include;
        options.push_back(include.c_str());
        options.push_back("-DPROJECTION_GRID=1");
    }
    bool packed=domain==256 || mode=="packed";
    auto header = read_file(source + "/layout.h");
    auto kernel = read_file(source + (mode=="scale" ? "/scale.cu" : packed ? "/and_wide.cu" : "/and.cu"));
    auto schedule = read_file(source + "/schedule.cuh");
    auto labels = read_file(source + "/label_pool.cuh");
    const auto scale_types=read_file(source+"/scale_types.h");
    const auto model_count=read_file(source+"/model_count.h"), count_result=read_file(source+"/count_result.cuh");
    const char* headers[]{header.c_str(), schedule.c_str(), labels.c_str(), scale_types.c_str(),
                          model_count.c_str(),count_result.c_str()};
    const char* names[]{"layout.h", "schedule.cuh", "label_pool.cuh", "scale_types.h",
                        "model_count.h","count_result.cuh"};
    nvrtcProgram program;
    checked(nvrtcCreateProgram(&program, kernel.c_str(), "and.cu", 6, headers, names));
    auto status = nvrtcCompileProgram(program, options.size(), options.data());
    size_t size;
    if (status != NVRTC_SUCCESS) {
        checked(nvrtcGetProgramLogSize(program, &size));
        std::vector<char> log(size);
        checked(nvrtcGetProgramLog(program, log.data()));
        throw std::runtime_error(log.data());
    }
    checked(nvrtcGetCUBINSize(program, &size));
    std::vector<char> binary(size);
    checked(nvrtcGetCUBIN(program, binary.data()));
    checked(nvrtcDestroyProgram(&program));
    std::ofstream out(output, std::ios::binary);
    out.write(binary.data(), binary.size());
    if (!out) throw std::runtime_error("cannot write cubin");
    int rtc_major, rtc_minor;
    checked(nvrtcVersion(&rtc_major, &rtc_minor));
    std::cout << arch << ' ' << rtc_major << '.' << rtc_minor << ' ' << domains;
    if (!mode.empty()) std::cout << ' ' << mode;
    if (!include.empty()) std::cout << " -DPROJECTION_GRID=1";
    std::cout << '\n';
}

struct Program {
    Id fields, domain;
    std::vector<Input> inputs;
    std::vector<Instruction> commands;
    std::vector<unsigned char> truth;
    Id scale{};
    Word pinned_cells{};
    Id count_shift{};
    std::vector<BinaryNode> binary{};
    std::vector<WideNode> initial_nodes{};
    std::vector<WideEdge> initial_edges{};
    std::vector<Id> initial_roots{};
    Id cube_crosses{21};
    bool imported_apply{};
    bool count_large{};
    bool count_on_demand{};
    bool compact_binary_nodes{};

    bool packed() const { return !initial_roots.empty(); }
    Id input_count() const { return packed() ? initial_roots.size()-2 : !binary.empty()?binary.size()-2:inputs.size(); }
};

#include "board.h"
#include "mixed.h"

static Program queens(Id n, bool prefix_order=false, Id depth=0, bool row_stars=false)
{
    Program p{n, n <= 8 ? 8u : n <= 16 ? 16u : 32u, {}, {}, {}};
    for (Id row = 0; row < n; ++row) p.inputs.push_back({depth ? RowMask : Row, row, 0});
    if (row_stars) {
        for (Id row=depth; row+1<n; ++row) p.inputs.push_back({QueenStar,row,0});
    } else if (prefix_order) {
        for (Id later=depth; later<n; ++later)
            for (Id row=depth; row<later; ++row) p.inputs.push_back({Pair,row,later});
    } else {
        for (Id row = 0; row < n; ++row)
            for (Id later = row + 1; later < n; ++later) p.inputs.push_back({Pair, row, later});
    }
    Id previous = 1;
    for (Id i = 0; i < p.inputs.size(); ++i) {
        p.commands.push_back({previous, 2+i});
        previous = 2 + p.inputs.size() + i;
    }
    return p;
}

static std::vector<std::vector<Id>> queens_prefixes(Id n, Id depth)
{
    std::vector<std::vector<Id>> prefixes;
    std::vector<Id> prefix;
    const Id board=(1u<<n)-1;
    const Id first_half=(1u<<((n+1)/2))-1;
    auto visit=[&](auto&& self, Id cols, Id left, Id right) -> void {
        if (prefix.size()==depth) {
            prefixes.push_back(prefix);
            return;
        }
        Id available=(prefix.empty()?first_half:board)&~(cols|left|right);
        for (; available; available &= available-1) {
            const Id bit=available&-available;
            prefix.push_back(bit);
            self(self,cols|bit,(left|bit)<<1,(right|bit)>>1);
            prefix.pop_back();
        }
    };
    // Reflect prefixes to count all boards from the left half and the odd center.
    visit(visit,0,0,0);
    return prefixes;
}

static Id set_queens_prefix(Program& p, const std::vector<Id>& prefix)
{
    Id cols=0, left=0, right=0;
    Id board=(1u<<p.fields)-1;
    for (Id row=0; row<p.fields; ++row) {
        const Id bit=row<prefix.size()?prefix[row]:0;
        p.inputs[row].second=bit?bit:board&~(cols|left|right);
        if (!p.inputs[row].second) return 0;
        cols |= bit;
        left=(left|bit)<<1;
        right=(right|bit)>>1;
    }
    return prefix.front()==(1u<<(p.fields/2))?1:2;
}

static Program truth_program()
{
    Program p{3, 8, {{Truth, 0, 0}, {Truth, 512, 0}, {Truth, 1024, 0}}, {}, {}};
    for (Id root = 0; root < 3; ++root) for (Id x = 0; x < 512; ++x) {
        Id a = x & 7, b = (x >> 3) & 7, c = x >> 6;
        // At b=0 all eight different field-1 pairs generate the same
        // nonterminal field-2 pair. With one thread per block this spans CTAs.
        p.truth.push_back(root == 0 ? (b ? c == a : (11u >> c) & 1u)
                          : root == 1 ? (b ? c == (a+1)%8 : (14u >> c) & 1u) : c < 3);
    }
    p.commands = {{2, 1}, {2, 3}, {3, 2}, {6, 4}, {2, 0}, {7, 7}, {4, 2}};
    return p;
}

struct Options {
    Id blocks=128, cutoff=256, threads=128, repeat=1, gc_interval=0, gc_trigger=0, node_limit=0;
    Id unique_log2=0, cache_log2=0, batch_log2=0, queue_capacity=0, pending_capacity=0;
    Id chain_size=0, group_width=0, capture_step=0, capture_field=0;
    std::vector<Id> gc_steps;
    std::string diagnostic, verify, pins, files, gc_log, step_log, prefix_log, prefix_report, operand_log, packed_gc;
    bool bounded=false, fused=false, retry=false, compact_life=false;
    bool projection_grid=false, all_grid=false, no_op_events=false, time_dispatch=false;
    bool label_metrics=false, limit_diagnostics=false, recycle_cache=false, compact_queues=false;
};

static Id capacity_power_of_two(Id entries)
{
    Id capacity=1;
    while (capacity<entries) capacity*=2;
    return capacity;
}

struct Engine {
    CUdevice device{};
    CUcontext context{};
    CUmodule module{};
    CUfunction build{}, begin{}, expand{}, prepare{}, dedup{}, publish{}, end{}, finish{};
    State host{};
    WideState host_wide{};
    CUdeviceptr state{}, inputs{}, commands{}, truth{}, report{}, layers{}, retention{}, gc_records{}, step_records{};
    CUfunction collect{}, set_cap{};
    CUfunction layered{};
    CUfunction recount{};
    CUdeviceptr count_values{}, count_order{}, count_histogram{}, count_offsets{}, count_answer{};
    Id count_blocks{};
    std::vector<Id> keep;
    std::vector<std::array<size_t,2>> gc_events;
    bool timed_ops=false;
    bool wide_mode;
    bool count_on_demand;
    std::vector<CUdeviceptr> allocations;
    std::vector<CUevent> events;
    std::array<Id,7> element_sizes{};
    std::vector<PackedEdge16> packed_inputs16;
    std::vector<BinaryCompactNode> compact_inputs;
    size_t bytes{}, free_bytes{};
    int driver{};
    const Options& options;
    Id blocks;

    Engine(const char* image, const Program& p, const Options& options)
        : wide_mode(p.packed()), count_on_demand(p.count_on_demand), options(options), blocks(options.blocks)
    {
        checked(cuInit(0));
        checked(cuDeviceGet(&device, 0));
        checked(cuDriverGetVersion(&driver));
        checked(cuDevicePrimaryCtxRetain(&context, device));
        checked(cuCtxSetCurrent(context));
        if (options.fused) checked(cuCtxSetLimit(CU_LIMIT_STACK_SIZE,16384));
        size_t total;
        checked(cuMemGetInfo(&free_bytes, &total));
        const auto binary = read_file(image);
        checked(cuModuleLoadData(&module, binary.data()));
        build = function("build_inputs"); begin = function("begin_and");
        expand = function("expand"); prepare = function("prepare"); dedup = function("deduplicate");
        publish = function("publish"); end = function("end_and"); finish = function("finish");
        if (options.projection_grid || options.all_grid) {
            int capable, multiprocessors, active;
            checked(cuDeviceGetAttribute(&capable,CU_DEVICE_ATTRIBUTE_COOPERATIVE_LAUNCH,device));
            if (!capable) throw std::runtime_error("device does not support cooperative launch");
            auto status=cuModuleGetFunction(&layered,module,options.chain_size ? "run_chain" : "run_layered");
            if (status==CUDA_ERROR_NOT_FOUND) throw std::runtime_error("rebuild the cubin with CUDA device headers");
            checked(status);
            checked(cuDeviceGetAttribute(&multiprocessors,CU_DEVICE_ATTRIBUTE_MULTIPROCESSOR_COUNT,device));
            checked(cuOccupancyMaxActiveBlocksPerMultiprocessor(&active,layered,options.threads,0));
            if (blocks>Id(multiprocessors*active))
                throw std::runtime_error("cooperative grid exceeds resident thread block capacity");
        }
        CUdeviceptr address;
        size_t length;
        checked(cuModuleGetGlobal(&address, &length, module, "sizes"));
        if (length!=4*sizeof(Id) && length!=5*sizeof(Id) && length!=sizeof(element_sizes))
            throw std::runtime_error("wrong CUDA ABI");
        checked(cuMemcpyDtoH(element_sizes.data(), address, length));
        if (element_sizes[3] != p.domain) throw std::runtime_error("cubin field domain disagrees with input");
        if (!element_sizes[4] && p.domain==256) element_sizes[4]=sizeof(WideEdge);
        if (!element_sizes[5]) element_sizes[5]=element_sizes[4];
        if (wide_mode != bool(element_sizes[4])) throw std::runtime_error("cubin storage layout disagrees with input");
        if (p.domain==2 && !wide_mode &&
            element_sizes[0]!=(p.compact_binary_nodes?sizeof(BinaryCompactNode):sizeof(BinaryNode)))
            throw std::runtime_error("cubin binary node layout disagrees with input");
        if (p.compact_binary_nodes) {
            compact_inputs.reserve(p.binary.size());
            for (const auto& node:p.binary)
                compact_inputs.push_back({{node.targets[0],node.targets[1]},
                                          {node.masks[0],node.masks[1]},node.field,node.degree});
        }

        host.fields = p.fields;
        host.inputs = p.input_count();
        host.steps = p.commands.size();
        host.exact_result=p.count_large;
        host.recycle_cache=options.recycle_cache;
        host.node_cap = 1u << (p.fields <= 8 ? 16 : p.fields <= 10 ? 19 : p.fields <= 12 ? 23 : 25);
        if (wide_mode) host.node_cap = 1u << (options.group_width ? (p.scale==12?23:24) : p.scale <= 54 ? 19 : p.scale <= 62 ? 22 : 23);
        host.unique_cap = host.node_cap * 2;
        host.cache_cap = host.node_cap * 4;
        host.queue_cap = 1u << (p.fields <= 8 ? 13 : p.fields <= 10 ? 16 : p.fields <= 12 ? 19 : 21);
        if (wide_mode) host.queue_cap = 1u << (options.group_width ? (p.scale==12?20:21) : p.scale <= 54 ? 16 : 19);
        host.pending_cap = options.bounded ? 1 : 4 * host.queue_cap;
        host.batch_cap = 2 * host.queue_cap;
        if (p.imported_apply) {
            // The 72-variable inputs use at most 8,131 nodes, 1,467 pairs
            // in a field and 6,372 pending pairs across all fields.
            // The upper crossing-count cases have over 260k pending pairs.
            // Their node and per-field queues grow more slowly.
            bool upper=p.scale>144, largest=p.scale>192;
            Id growth=largest?6:upper?5:p.scale>112?3:p.scale>80?2:p.scale>72?1:0;
            host.node_cap=1u<<(14+growth);
            host.unique_cap=host.node_cap*2;
            host.cache_cap=host.node_cap*(upper?2:4);
            host.queue_cap=1u<<(upper?(largest?16:15):11+growth);
            host.pending_cap=1u<<(14+growth);
            host.batch_cap=host.queue_cap*2;
        }
        if (p.domain==2 && p.fields>14) {
            host.node_cap=1u<<(p.fields<=58?21:25);
            host.unique_cap=host.node_cap*2;
            host.cache_cap=host.node_cap*4;
            host.queue_cap=1u<<(p.fields<=58?18:21);
            host.pending_cap=host.queue_cap*8;
            host.batch_cap=host.queue_cap*2;
        }
        if (p.domain==2 && p.count_shift*2==p.fields && p.fields>14) {
            host.node_cap=1u<<(p.scale>=104?21:p.scale>=80?20:19);
            host.unique_cap=host.node_cap*2;
            host.cache_cap=host.node_cap*4;
            host.queue_cap=1u<<(p.count_large?11:13);
            host.pending_cap=1u<<16;
            host.batch_cap=host.queue_cap*2;
        }
        if (p.domain==2 && p.scale==128 && !p.count_shift) {
            host.queue_cap=1u<<8;
            host.pending_cap=1u<<10;
            host.batch_cap=1u<<9;
        }
        if (p.cube_crosses > 21) {
            // The unpinned 22-cross cube creates about 46M nodes and 84M cached pairs.
            host.node_cap=1u<<26;
            host.unique_cap=1u<<27;
            host.cache_cap=1u<<28;
            host.queue_cap=1u<<21;
            host.pending_cap=1u<<23;
            host.batch_cap=1u<<22;
        }
        if (options.node_limit) {
            host.node_cap=options.node_limit;
            host.unique_cap=capacity_power_of_two(host.node_cap*2);
            host.cache_cap=capacity_power_of_two(host.node_cap*8);
        }
        if (options.compact_life) {
            bool small=p.scale==4;
            bool large=p.scale>=7;
            host.node_cap=1u<<(small?21:large?25:24);
            host.unique_cap=host.node_cap*2;
            host.cache_cap=1u<<(options.cache_log2?options.cache_log2:small?23:large?27:26);
            host.queue_cap=1u<<(small?16:large?20:17);
            host.pending_cap=1u<<(small?19:large?23:20);
            host.batch_cap=host.queue_cap*2;
        }
        if (options.node_limit && options.compact_life) {
            host.node_cap=options.node_limit;
            host.unique_cap=capacity_power_of_two(host.node_cap*2);
        }
        if (options.cache_log2) host.cache_cap=1u<<options.cache_log2;
        if (options.unique_log2) {
            host.unique_cap=1u<<options.unique_log2;
            if (host.unique_cap<=host.node_cap)
                throw std::runtime_error("unique table must have more slots than the node arena");
        }
        if (options.queue_capacity) {
            host.queue_cap=options.queue_capacity;
            host.batch_cap=capacity_power_of_two(host.queue_cap*2);
        }
        if (options.batch_log2) {
            host.batch_cap=1u<<options.batch_log2;
            if (host.batch_cap<=host.queue_cap)
                throw std::runtime_error("batch table must be larger than a field's queue");
        }
        if (options.pending_capacity) host.pending_cap=options.pending_capacity;
        size_t queue_slots=size_t(host.fields)*host.queue_cap;
        size_t queue_entries=0;
        if (options.compact_queues) {
            host.queue_chunk_stride=(host.queue_cap+QueueChunk-1)/QueueChunk;
            host.queue_chunk_capacity=(host.pending_cap+QueueChunk-1)/QueueChunk+host.fields;
            queue_slots=size_t(host.queue_chunk_capacity)*QueueChunk;
            queue_entries=size_t(host.fields)*host.queue_chunk_stride;
        }
        if (p.binary.size()>host.node_cap) throw std::runtime_error("input graph exceeds arena");
        host.count_shift=p.count_shift;
        host.imported_nodes=p.binary.size();
        host.root_count=2+host.inputs+host.steps;
        host.cutoff = options.cutoff;
        host.diagnostic = !options.diagnostic.empty();
        size_t planned = size_t(host.node_cap) * element_sizes[0] + host.unique_cap * sizeof(Id)
            + size_t(host.cache_cap) * (sizeof(Word) + sizeof(Id))
            + (queue_slots + queue_entries) * sizeof(Id)
            + size_t(host.pending_cap) * element_sizes[1] + size_t(host.queue_cap) * element_sizes[2]
            + host.batch_cap * sizeof(Word);
        if (wide_mode) {
            host_wide.edge_capacity = 1u << (p.scale <= 54 ? 22 : p.scale <= 62 ? 26 : 27);
            host_wide.scratch_capacity = 1u << (p.scale <= 54 ? 20 : 24);
            if (options.group_width) {
                host_wide.edge_capacity=1u<<(p.domain==16?27:26);
                host_wide.scratch_capacity=1u<<(p.domain==16?24:25);
            }
            if (p.cube_crosses > 21) {
                host_wide.edge_capacity=320u<<20;
                host_wide.scratch_capacity=48u<<20;
            }
            if (p.imported_apply) {
                Id exponent=p.scale>112?23:p.scale>80?21:p.scale>72?20:p.scale>64?19:18;
                Id capacity=p.scale>192?36u<<20:p.scale>144?20u<<20:1u<<exponent;
                host_wide.edge_capacity=host_wide.scratch_capacity=capacity;
            }
            planned+=size_t(host_wide.edge_capacity)*element_sizes[5]+size_t(host_wide.scratch_capacity)*element_sizes[4];
            if (element_sizes[6]) {
                host_wide.label_capacity=1u<<20;
                host_wide.value_capacity=element_sizes[6]==2?1u<<25:0;
                planned+=size_t(host_wide.label_capacity)*(sizeof(Id)+(element_sizes[6]==1?sizeof(WideMask):sizeof(SparseLabel)))
                    +host_wide.value_capacity;
                if (p.initial_edges.size()>host_wide.scratch_capacity) throw std::runtime_error("input edge staging exceeds scratch arena");
            }
        }
        if (p.count_large && !count_on_demand)
            planned+=size_t(host.node_cap)*(sizeof(ModelCount)+sizeof(Id))
                +(2*host.fields+1)*sizeof(Id)+sizeof(ModelCount);
        if (options.gc_interval || !options.gc_steps.empty() || options.retry)
            planned+=size_t(host.node_cap)*sizeof(Id)+host.root_count*sizeof(Id)
                +(host.steps+1)*sizeof(GcRecord);
        if (options.limit_diagnostics)
            std::cerr << "NDD_ARENA planned_bytes=" << planned << " free_bytes=" << free_bytes
                      << " total_bytes=" << total << " node_capacity=" << host.node_cap
                      << " cache_capacity=" << host.cache_cap << " queue_capacity=" << host.queue_cap
                      << " pending_capacity=" << host.pending_cap << '\n';
        if (planned > free_bytes) throw std::runtime_error("device arena exceeds free VRAM");
        state = allocate(wide_mode ? sizeof(WideState) : sizeof(State));
        if (!wide_mode && !p.inputs.empty()) inputs = allocate(p.inputs.size() * sizeof(Input));
        commands = allocate(p.commands.size() * sizeof(Instruction));
        if (!p.truth.empty()) truth = allocate(p.truth.size());
        report = allocate(wide_mode ? sizeof(WideReport) : sizeof(Report));
        if (host.diagnostic) layers = allocate(size_t(host.steps) * host.fields * sizeof(Layer));

        host.input = address_of<const Input>(inputs);
        host.instructions = address_of<const Instruction>(commands);
        host.truth = address_of<const unsigned char>(truth);
        host.report = address_of<Report>(report);
        host.layers = address_of<Layer>(layers);
        host.roots = address_of<Id>(allocate((2 + host.inputs + host.steps) * sizeof(Id)));
        host.node_data = address_of<void>(allocate(size_t(host.node_cap) * element_sizes[0]));
        host.unique = address_of<Id>(allocate(host.unique_cap * sizeof(Id)));
        host.cache = address_of<Word>(allocate(size_t(host.cache_cap) * sizeof(Word)));
        host.results = address_of<Id>(allocate(host.cache_cap * sizeof(Id)));
        host.queues = address_of<Id>(allocate(queue_slots * sizeof(Id)));
        if (queue_entries) host.queue_chunks=address_of<Id>(allocate(queue_entries*sizeof(Id)));
        host.pending = address_of<void>(allocate(size_t(host.pending_cap) * element_sizes[1]));
        host.keys = address_of<void>(allocate(size_t(host.queue_cap) * element_sizes[2]));
        host.batch = address_of<Word>(allocate(host.batch_cap * sizeof(Word)));
        if (p.count_large) {
            recount=function("count_result");
            int active,multiprocessors;
            checked(cuDeviceGetAttribute(&multiprocessors,CU_DEVICE_ATTRIBUTE_MULTIPROCESSOR_COUNT,device));
            checked(cuOccupancyMaxActiveBlocksPerMultiprocessor(&active,recount,options.threads,0));
            count_blocks=std::min(32,active*multiprocessors);
            if (!count_on_demand) allocate_count_buffers(host.node_cap);
        }
        timed_ops=!options.no_op_events && !options.chain_size && (!options.step_log.empty() ||
            std::any_of(p.commands.begin(),p.commands.end(),[](auto op){return op.operation!=And;}));
        if (!options.step_log.empty()) {
            step_records=allocate(host.steps*sizeof(StepRecord));
            host.trace=address_of<StepRecord>(step_records);
        }
        if (options.gc_interval || !options.gc_steps.empty() || options.retry) {
            collect=function("collect_live");
            set_cap=function("set_pending_cap");
            keep.resize(host.root_count);
            for (Id i=0;i<p.commands.size();++i) {
                const auto& command=p.commands[i];
                keep[command.left]=i;
                if (command.operation!=Exist) keep[command.right]=i;
            }
            keep.back()=p.commands.size();
            retention=allocate(keep.size()*sizeof(Id));
            host.retained=address_of<const Id>(retention);
            host.remap=address_of<Id>(allocate(host.node_cap*sizeof(Id)));
            gc_records=allocate((p.commands.size()+1)*sizeof(GcRecord));
        }
        if (wide_mode) {
            host_wide.base = host;
            host_wide.edges = address_of<void>(allocate(size_t(host_wide.edge_capacity)*element_sizes[5]));
            host_wide.scratch = address_of<void>(allocate(size_t(host_wide.scratch_capacity)*element_sizes[4]));
            host_wide.input_roots = address_of<Id>(allocate(p.initial_roots.size()*sizeof(Id)));
            host_wide.input_nodes = p.initial_nodes.size();
            host_wide.input_edges = p.initial_edges.size();
            if (element_sizes[6]) {
                host_wide.label_status=address_of<Id>(allocate(host_wide.label_capacity*sizeof(Id)));
                host_wide.labels=address_of<void>(allocate(size_t(host_wide.label_capacity)*
                    (element_sizes[6]==1?sizeof(WideMask):sizeof(SparseLabel))));
                if (host_wide.value_capacity)
                    host_wide.label_values=address_of<unsigned char>(allocate(host_wide.value_capacity));
            }
            if (!options.operand_log.empty()) {
                host_wide.captured=address_of<Word>(allocate((size_t(host.queue_cap)+1)*sizeof(Word)));
                host_wide.capture_step=options.capture_step;
                host_wide.capture_field=options.capture_field;
            }
            if (p.domain==16) for (const auto& e:p.initial_edges)
                packed_inputs16.push_back({{Mask(e.mask.words[0])},e.target});
        }
        if (options.limit_diagnostics)
            std::cerr << "NDD_RESERVED device_bytes=" << bytes << '\n';
        if (host.diagnostic) {
            // An event after each field phase measures the whole dispatch window.
            events.reserve(size_t(host.steps) * (host.fields * 4 + 1) + 4);
            for (size_t i=0; i<size_t(host.steps) * (host.fields * 4 + 1) + 4; ++i) add_event();
        } else {
            size_t total=4+(timed_ops?host.steps:0)+(collect?2*host.steps+4:0);
            for (size_t i=0;i<total;++i) add_event();
        }
    }

    ~Engine() { close(); }

    void close()
    {
        if (!context) return;
        for (auto event : events) cuEventDestroy(event);
        for (auto address : allocations) cuMemFree(address);
        if (module) cuModuleUnload(module);
        cuCtxSetCurrent(nullptr);
        cuDevicePrimaryCtxRelease(device);
        context = nullptr;
    }

    template <typename T> static T* address_of(CUdeviceptr p) { return reinterpret_cast<T*>(p); }
    static CUdeviceptr device_ptr(const void* p) { return reinterpret_cast<CUdeviceptr>(p); }

    CUfunction function(const char* name)
    {
        CUfunction result;
        checked(cuModuleGetFunction(&result, module, name));
        return result;
    }

    CUdeviceptr allocate(size_t size)
    {
        CUdeviceptr ptr;
        checked(cuMemAlloc(&ptr, size));
        allocations.push_back(ptr);
        bytes += size;
        return ptr;
    }

    void allocate_count_buffers(Id nodes)
    {
        count_values=allocate(size_t(nodes)*sizeof(ModelCount));
        count_order=allocate(size_t(nodes)*sizeof(Id));
        count_histogram=allocate(host.fields*sizeof(Id));
        count_offsets=allocate((host.fields+1)*sizeof(Id));
        count_answer=allocate(sizeof(ModelCount));
    }

    void launch_count()
    {
        void* args[]{&state,&count_values,&count_order,&count_histogram,&count_offsets,&count_answer};
        checked(cuLaunchCooperativeKernel(recount,count_blocks,1,1,options.threads,1,1,0,nullptr,args));
    }

    void add_event()
    {
        CUevent event;
        checked(cuEventCreate(&event, 0));
        events.push_back(event);
    }

    static void launch(CUfunction kernel, Id blocks, Id threads, void** args)
    {
        checked(cuLaunchKernel(kernel, blocks,1,1, threads,1,1, 0, nullptr, args, nullptr));
    }

    struct Run {
        Report report;
        ModelCount exact{};
        Id wide_edges{}, wide_peak_edges{}, distinct_labels{}, value_bytes{};
        std::array<double,5> op_times{};
        double gc_ms{};
        Id collections{}, recovered_nodes{}, peak_live{}, gc_recovered_errors{};
        size_t gc_readback{};
        double wall, submit, dispatch;
        float build, apply, count;
    };

    Run run(const Program& p)
    {
        size_t clock = 0;
        auto mark = [&] { checked(cuEventRecord(events.at(clock++), nullptr)); };
        auto reset = [](const void* addr, size_t bytes) {
            checked(cuMemsetD32Async(device_ptr(addr), 0, bytes / 4, nullptr));
        };
        auto started = Clock::now();
        // Blocking uploads are issued before any compute. Queue lengths never leave the stream.
        if (wide_mode) {
            checked(cuMemcpyHtoD(state,&host_wide,sizeof(host_wide)));
            checked(cuMemcpyHtoD(device_ptr(host.node_data),p.initial_nodes.data(),p.initial_nodes.size()*sizeof(WideNode)));
            const void* edges=p.domain==16?static_cast<const void*>(packed_inputs16.data()):p.initial_edges.data();
            const void* edge_destination=element_sizes[6]?host_wide.scratch:host_wide.edges;
            checked(cuMemcpyHtoD(device_ptr(edge_destination),edges,p.initial_edges.size()*element_sizes[4]));
            checked(cuMemcpyHtoD(device_ptr(host_wide.input_roots),p.initial_roots.data(),p.initial_roots.size()*sizeof(Id)));
        } else {
            checked(cuMemcpyHtoD(state, &host, sizeof(host)));
            if (inputs) checked(cuMemcpyHtoD(inputs,p.inputs.data(),p.inputs.size()*sizeof(Input)));
            if (!compact_inputs.empty())
                checked(cuMemcpyHtoD(device_ptr(host.node_data),compact_inputs.data(),
                                      compact_inputs.size()*sizeof(BinaryCompactNode)));
            else if (!p.binary.empty())
                checked(cuMemcpyHtoD(device_ptr(host.node_data),p.binary.data(),p.binary.size()*sizeof(BinaryNode)));
        }
        checked(cuMemcpyHtoD(commands, p.commands.data(), p.commands.size() * sizeof(Instruction)));
        if (truth) checked(cuMemcpyHtoD(truth,p.truth.data(),p.truth.size()));
        if (retention) checked(cuMemcpyHtoD(retention,keep.data(),keep.size()*sizeof(Id)));
        gc_events.clear();
        std::vector<std::array<size_t,3>> op_events;
        mark();
        reset(host.unique, host.unique_cap * sizeof(Id));
        reset(host.cache, host.cache_cap * sizeof(Word));
        reset(host.batch, host.batch_cap * sizeof(Word));
        if (host_wide.label_status) reset(host_wide.label_status,host_wide.label_capacity*sizeof(Id));
        if (host_wide.captured) reset(host_wide.captured,sizeof(Word));
        if (gc_records) checked(cuMemsetD32Async(gc_records,0,(host.steps+1)*sizeof(GcRecord)/4,nullptr));
        if (host.diagnostic) reset(host.layers, size_t(host.steps) * host.fields * sizeof(Layer));
        void* state_only[]{&state};
        launch(build, 1, 1, state_only);
        mark();
        auto submit=[&](Id step) {
            void* step_only[]{&state, &step};
            const auto& command=p.commands[step];
            bool cooperative=layered && (options.all_grid || command.operation==Exist);
            Id first=host.diagnostic?0:command.first;
            Id last=host.diagnostic||!command.last?host.fields:command.last;
            if (command.operation==Fused) {
                launch(function("fused_product"),1,1,step_only);
            } else if (cooperative) {
                void* args[]{&state,&step,&first,&last};
                checked(cuLaunchCooperativeKernel(layered,blocks,1,1,options.threads,1,1,0,nullptr,args));
            } else {
                launch(begin,1,1,step_only);
                for (Id field=first;field<last;++field) {
                    void* args[]{&state,&step,&field};
                    launch(expand,blocks,options.threads,args);
                    if (host.diagnostic) mark();
                }
                for (Id field=last;field-- > first;) {
                    void* args[]{&state,&step,&field}, *only_field[]{&state,&field};
                    launch(prepare,blocks,options.threads,args);
                    if (host.diagnostic) mark();
                    launch(dedup,blocks,options.threads,args);
                    if (host.diagnostic) mark();
                    launch(publish,blocks,options.threads,only_field);
                    if (host.diagnostic) mark();
                }
            }
            if (!cooperative) launch(end,1,1,step_only);
            if (host.diagnostic || timed_ops) mark();
        };
        auto collect_at=[&](Id recover) {
            if (!recover && options.gc_trigger) {
                Id allocated;
                checked(cuMemcpyDtoH(&allocated,state+offsetof(State,nodes),sizeof(allocated)));
                if (allocated<options.gc_trigger) return;
            }
            Id slot=gc_events.size();
            size_t begin=clock;
            mark();
            reset(host.unique,host.unique_cap*sizeof(Id));
            reset(host.cache,host.cache_cap*sizeof(Word));
            reset(host.batch,host.batch_cap*sizeof(Word));
            reset(host.remap,host.node_cap*sizeof(Id));
            void* args[]{&state,&recover,&gc_records,&slot};
            launch(collect,1,1,args);
            gc_events.push_back({begin,clock});
            mark();
        };
        auto dispatch_start = options.time_dispatch ? Clock::now() : Clock::time_point{};
        for (Id step=0;step<host.steps;) {
            if (options.chain_size) {
                Id stop=step+std::min(options.chain_size,host.steps-step);
                void* args[]{&state,&step,&stop};
                checked(cuLaunchCooperativeKernel(layered,blocks,1,1,options.threads,1,1,0,nullptr,args));
                step=stop;
                continue;
            }
            size_t previous=clock-1;
            if (options.retry && step==1) {
                Id cap=0;
                void* cap_args[]{&state,&cap};
                launch(set_cap,1,1,cap_args);
                submit(step);
                collect_at(1);
                cap=host.pending_cap;
                launch(set_cap,1,1,cap_args);
                previous=clock-1;
            }
            submit(step);
            if (timed_ops) op_events.push_back({p.commands[step].operation,previous,clock-1});
            if ((options.gc_interval && (step+1)%options.gc_interval==0) ||
                std::binary_search(options.gc_steps.begin(),options.gc_steps.end(),step+1))
                collect_at(0);
            ++step;
        }
        auto dispatch = options.time_dispatch ? ms(dispatch_start) : 0;
        mark();
        launch(finish, 1, 1, state_only);
        if (recount && !count_on_demand) launch_count();
        mark();
        Run result{};
        result.dispatch = dispatch;
        result.submit = ms(started);
        if (wide_mode) {
            WideReport wide_report{};
            checked(cuMemcpyDtoH(&wide_report,report,sizeof(wide_report)));
            result.report=wide_report.base;
            result.wide_edges=wide_report.allocated_edges;
            result.wide_peak_edges=wide_report.peak_edges;
            result.distinct_labels=wide_report.labels;
            result.value_bytes=wide_report.value_bytes;
        } else checked(cuMemcpyDtoH(&result.report, report, sizeof(Report)));
        double extra_count=0;
        if (count_on_demand && !result.report.error) {
            // A false root proves the count is zero without a second arena.
            auto start_count=Clock::now();
            Id root;
            checked(cuMemcpyDtoH(&root,device_ptr(host.roots+1+host.inputs+result.report.completed),sizeof(root)));
            if (root) {
                if (!count_values) {
                    allocate_count_buffers(result.report.nodes);
                    if (options.limit_diagnostics)
                        std::cerr << "NDD_RESERVED device_bytes=" << bytes << '\n';
                }
                launch_count();
                checked(cuMemcpyDtoH(&result.exact,count_answer,sizeof(result.exact)));
            }
            extra_count=ms(start_count);
        } else if (recount && !result.report.error) {
            checked(cuMemcpyDtoH(&result.exact,count_answer,sizeof(result.exact)));
        }
        result.wall = ms(started);
        result.build = device_ms(0, 1);
        result.apply = device_ms(1, clock-2);
        result.count = device_ms(clock-2, clock-1)+extra_count;
        std::vector<float> step_times;
        for (auto t:op_events) {
            float duration=device_ms(t[1],t[2]);
            result.op_times[t[0]]+=duration;
            if (step_records) step_times.push_back(duration);
        }
        if (!gc_events.empty()) {
            std::vector<GcRecord> info(gc_events.size());
            result.gc_readback=info.size()*sizeof(GcRecord);
            checked(cuMemcpyDtoH(info.data(),gc_records,result.gc_readback));
            std::ofstream out(options.gc_log);
            if (!options.gc_log.empty())
                out << "step,before,after,live_edges,retained,released,recovered_error,gc_ms\n";
            for (Id i=0;i<info.size();++i) {
                const auto& r=info[i];
                if (!r.after) continue;
                double duration=device_ms(gc_events[i][0],gc_events[i][1]);
                result.gc_ms+=duration;
                ++result.collections;
                result.recovered_nodes+=r.before-r.after;
                result.peak_live=std::max(result.peak_live,r.after);
                if (r.recovered_error) ++result.gc_recovered_errors;
                if (out) out << r.step << ',' << r.before << ',' << r.after << ',' << r.live_edges << ','
                             << r.roots_kept << ',' << r.roots_released << ',' << r.recovered_error << ',' << duration << '\n';
            }
            if (options.retry && (info.front().recovered_error!=EdgesFull || info.front().step!=1))
                throw std::runtime_error("injected capacity failure did not preserve the recovery checkpoint");
        }
        if (step_records) {
            std::vector<StepRecord> trace(result.report.completed);
            checked(cuMemcpyDtoH(trace.data(),step_records,trace.size()*sizeof(StepRecord)));
            std::ofstream out(options.step_log);
            out << "step,operation,left,right,nodes,allocated_edges,scratch_edges,elapsed_ms,first_field,past_last_field,launches\n";
            constexpr const char* names[]{"AND","OR","DIFF","EXIST","FUSED"};
            for (Id i=0;i<trace.size();++i) {
                const auto& op=p.commands[i];
                const auto& row=trace[i];
                Id last=op.last?op.last:host.fields;
                Id launches=layered&&(options.all_grid||op.operation==Exist)?1:
                    op.operation==Fused?2:2+4*(last-op.first);
                out << i << ',' << names[op.operation] << ',' << op.left << ',' << op.right << ',' << row.nodes << ','
                    << row.edges << ',' << row.scratch_edges << ',' << step_times[i] << ','
                    << op.first << ',' << last << ',' << launches << '\n';
            }
            if (!out) throw std::runtime_error("cannot write operation diagnostics");
        }
        if (host.diagnostic) write_layers();
        return result;
    }

    float device_ms(size_t start, size_t end)
    {
        float duration;
        checked(cuEventElapsedTime(&duration, events[start], events[end]));
        return duration;
    }

    void write_layers()
    {
        std::vector<Layer> profile(size_t(host.steps) * host.fields);
        checked(cuMemcpyDtoH(profile.data(), layers, profile.size() * sizeof(Layer)));
        std::ofstream out(options.diagnostic);
        out << "step,field,pairs,blocks,narrow,candidates,nonempty,pair_requests,cache_or_pair_hits,unique_hits,"
               "batch_hits,cache_probes,published,expand_ms,prepare_ms,dedup_ms,publish_ms,end_and_ms\n";
        size_t cursor = 1;
        for (Id step=0; step < host.steps; ++step) {
            std::vector<std::array<float,4>> times(host.fields);
            for (Id f=0; f<host.fields; ++f) {
                times[f][0] = device_ms(cursor, cursor+1);
                ++cursor;
            }
            for (Id f=host.fields; f-- > 0;) for (Id k=1; k<4; ++k) {
                times[f][k] = device_ms(cursor, cursor+1);
                ++cursor;
            }
            float end_ms = device_ms(cursor, cursor+1);
            ++cursor;
            for (Id f=0; f<host.fields; ++f) {
                const auto& p = profile[step*host.fields+f];
                out << step << ',' << f << ',' << p.pairs << ',' << p.blocks << ',' << p.narrow << ','
                    << p.candidates << ',' << p.nonempty << ',' << p.requests << ',' << p.duplicates << ','
                    << p.unique_hits << ',' << p.batch_hits << ',' << p.cache_probes << ',' << p.published;
                for (float duration : times[f]) out << ',' << duration;
                out << ',' << (f == 0 ? end_ms : 0.0f) << '\n';
            }
        }
        if (!out) throw std::runtime_error("cannot write layer diagnostics");
    }
};

#include "verify.h"

#include "scale_run.h"

int main(int argc, char** argv) try {
    if (argc>=2 && std::string(argv[1])=="scale") return run_scale(argc,argv);
    auto start = Clock::now();
    if (argc >= 2 && std::string(argv[1]) == "compile") {
        if (argc != 5 && argc != 6)
            throw std::runtime_error("compile SOURCE OUTPUT DOMAIN [collide|packed|shared|sparse|scale|compact-binary]");
        std::string mode=argc==6?argv[5]:"";
        Id domain=std::stoul(argv[4]);
        if (!mode.empty() && mode!="collide" && ((mode!="scale" && mode!="compact-binary") || domain!=2) &&
            (mode!="packed" || domain!=16) &&
            (domain!=256 || (mode!="shared" && mode!="sparse")))
            throw std::runtime_error("invalid CUDA layout");
        compile(argv[2], argv[3], domain, mode);
        return 0;
    }
    if (argc == 2 && std::string(argv[1]) == "lines") {
        for (const auto& line:winning_lines()) {
            for (size_t i=0; i<line.size(); ++i) std::cout << (i ? " " : "") << line[i];
            std::cout << '\n';
        }
        return 0;
    }
    if (argc < 5) throw std::runtime_error("usage: bench CUBIN N|truth|ttt54|ttt62|ttt64 BLOCKS CUTOFF [--verify all|sample] "
                                            "[--diag PATH] [--repeat N] [--threads N] [--bounded] "
                                            "[--partition-first-row] [--crosses 22]");
    std::string workload=argv[2];
    bool truth=workload=="truth", ttt=workload.rfind("ttt",0)==0, life_run=workload.rfind("life",0)==0;
    bool apply_run=workload.rfind("apply",0)==0, rel=workload=="next"||workload=="prev", stress=workload=="session";
    bool fixture=workload.rfind("mixed",0)==0;
    bool special=life_run||apply_run||rel||stress||fixture;
    Id n=truth?3:apply_run?std::stoul(workload.substr(5)):stress?128:rel?0:fixture?std::stoul(workload.substr(5)):std::stoul(life_run?workload.substr(4):ttt?workload.substr(3):workload);
    if ((!truth && !ttt && !special && (n<8 || n>27)) || (ttt && (n<54 || n>64 || n%2)) ||
        (life_run && (n<4 || n>(MaxFields-12)/10)) || (fixture && n!=2 && n!=16 && n!=256))
        throw std::runtime_error("unsupported board size");
    Options options;
    bool partition=false, prefix_order=false, row_stars=false;
    bool stream_life=false, compact_binary_nodes=false, forward_projection=false;
    Id prefix_depth=0;
    Id crosses = 21;
    Operation apply_op = Or;
    std::string apply_expected = "7447876800896896";
    options.blocks = std::stoul(argv[3]);
    options.cutoff = std::stoul(argv[4]);
    for (int i = 5; i < argc; ++i) {
        std::string name = argv[i];
        if (name == "--retry") { options.retry=true; continue; }
        if (name == "--fused") { options.fused=true; continue; }
        if (name == "--compact-life") { options.compact_life=true; continue; }
        if (name == "--projection-grid") { options.projection_grid=true; continue; }
        if (name == "--all-grid") { options.all_grid=true; continue; }
        if (name == "--no-op-events") { options.no_op_events=true; continue; }
        if (name == "--time-dispatch") { options.time_dispatch=true; continue; }
        if (name == "--label-metrics") { options.label_metrics=true; continue; }
        if (name == "--bounded") { options.bounded = true; continue; }
        if (name == "--partition-first-row") { partition = true; continue; }
        if (name == "--queens-prefix-order") { prefix_order=true; continue; }
        if (name == "--queens-row-stars") { row_stars=true; continue; }
        if (name == "--stream-life") { stream_life=true; continue; }
        if (name == "--life-forward-projection") { forward_projection=true; continue; }
        if (name == "--compact-life-nodes") { compact_binary_nodes=true; continue; }
        if (name == "--limit-diagnostics") { options.limit_diagnostics=true; continue; }
        if (name == "--recycle-cache") { options.recycle_cache=true; continue; }
        if (name == "--compact-queues") { options.compact_queues=true; continue; }
        if (++i == argc) throw std::runtime_error("missing option value");
        if (name == "--verify") options.verify = argv[i];
        else if (name == "--diag") options.diagnostic = argv[i];
        else if (name == "--repeat") options.repeat = std::stoul(argv[i]);
        else if (name == "--threads") options.threads = std::stoul(argv[i]);
        else if (name == "--chain-size") {
            options.chain_size=std::stoul(argv[i]);
            if (!options.chain_size) throw std::runtime_error("positive chain size required");
        }
        else if (name == "--pins") options.pins = argv[i];
        else if (name == "--apply-op") {
            std::string op=argv[i];
            if (!apply_run || (op!="and" && op!="or")) throw std::runtime_error("invalid Apply operator");
            apply_op=op=="and"?And:Or;
        }
        else if (name == "--expected-count") {
            if (!apply_run) throw std::runtime_error("expected count option requires Apply");
            apply_expected=argv[i];
            if (apply_expected.empty() || apply_expected.find_first_not_of("0123456789")!=std::string::npos)
                throw std::runtime_error("invalid expected model count");
        }
        else if (name == "--crosses") {
            crosses = std::stoul(argv[i]);
            if (!ttt || n != 64 || crosses != 22)
                throw std::runtime_error("22 crosses require the unpinned cube");
        }
        else if (name == "--group-width") {
            options.group_width=std::stoul(argv[i]);
            if (options.group_width!=4 && options.group_width!=8) throw std::runtime_error("expected field width 4 or 8");
        }
        else if (name == "--prefix-report") options.prefix_report=argv[i];
        else if (name == "--collect-packed") options.packed_gc=argv[i];
        else if (name == "--capture-layer") {
            std::string spec=argv[i];
            auto first=spec.find(':'), last=first==std::string::npos?first:spec.find(':',first+1);
            if (last==std::string::npos || last+1==spec.size()) throw std::runtime_error("expected STEP:FIELD:PATH");
            options.capture_step=std::stoul(spec.substr(0,first));
            options.capture_field=std::stoul(spec.substr(first+1,last-first-1));
            options.operand_log=spec.substr(last+1);
        }
        else if (name == "--files") options.files=argv[i];
        else if (name == "--gc") options.gc_interval=std::stoul(argv[i]);
        else if (name == "--gc-trigger") options.gc_trigger=std::stoul(argv[i]);
        else if (name == "--gc-at") options.gc_steps.push_back(std::stoul(argv[i]));
        else if (name == "--node-limit") options.node_limit=std::stoul(argv[i]);
        else if (name == "--unique-log2") options.unique_log2=std::stoul(argv[i]);
        else if (name == "--cache-log2") options.cache_log2=std::stoul(argv[i]);
        else if (name == "--batch-log2") options.batch_log2=std::stoul(argv[i]);
        else if (name == "--queue-capacity") options.queue_capacity=std::stoul(argv[i]);
        else if (name == "--queue-log2") {
            Id bits=std::stoul(argv[i]);
            if (bits<8 || bits>27) throw std::runtime_error("queue exponent must be within [8,27]");
            options.queue_capacity=1u<<bits;
        }
        else if (name == "--pending-capacity") options.pending_capacity=std::stoul(argv[i]);
        else if (name == "--queens-prefix-depth") prefix_depth=std::stoul(argv[i]);
        else if (name == "--gc-log") options.gc_log=argv[i];
        else if (name == "--step-log") options.step_log=argv[i];
        else if (name == "--prefix-log") options.prefix_log=argv[i];
        else throw std::runtime_error("unknown option");
    }
    const bool queen_run=!truth && !ttt && !special;
    const bool collect_requested=options.gc_interval || !options.gc_steps.empty();
    std::sort(options.gc_steps.begin(),options.gc_steps.end());
    if (!options.blocks || !options.repeat || !options.threads || options.threads > 1024 ||
        (options.verify == "all" && n != 8) ||
        (!options.verify.empty() && options.verify != "all" && options.verify != "sample") ||
        (options.bounded && !truth) || (options.repeat > 1 && !options.diagnostic.empty()) ||
        (life_run && (n>11 || compact_binary_nodes) && options.repeat!=1) ||
        (partition && (truth || ttt || special || options.repeat != 1 || !options.verify.empty() || !options.diagnostic.empty())) ||
        (options.fused && (!rel || !options.diagnostic.empty())) ||
        (options.retry && !stress) ||
        (collect_requested && (!(stress || life_run || (queen_run && !options.group_width)) ||
            options.chain_size || !options.verify.empty())) ||
        (options.gc_trigger && (!collect_requested || (options.node_limit && options.gc_trigger>=options.node_limit))) ||
        ((options.retry || collect_requested) && !options.diagnostic.empty()) ||
        (options.recycle_cache && (!options.all_grid || !(life_run || (queen_run && !options.group_width)))) ||
        (options.compact_queues && (!compact_binary_nodes || !options.all_grid)) ||
        (options.compact_life && !life_run) ||
        ((stream_life || compact_binary_nodes || forward_projection) && !life_run) ||
        ((stream_life || forward_projection) && !options.verify.empty()) ||
        ((prefix_order || row_stars) && (!queen_run || options.group_width || !options.verify.empty())) ||
        (prefix_order && row_stars) ||
        (prefix_depth && (!(prefix_order || row_stars) || partition || prefix_depth>4 ||
            options.repeat!=1 || !options.diagnostic.empty())) ||
        (row_stars && partition) ||
        (queen_run && n>16 && !options.verify.empty()) ||
        (options.cache_log2 && (options.cache_log2<10 || options.cache_log2>29)) ||
        (options.unique_log2 && (options.unique_log2<10 || options.unique_log2>29)) ||
        (options.batch_log2 && (options.batch_log2<9 || options.batch_log2>28)) ||
        (options.queue_capacity && (options.queue_capacity<256 || options.queue_capacity>(1u<<27))) ||
        (options.pending_capacity && (options.pending_capacity<256 || options.pending_capacity>(1u<<29))) ||
        (options.projection_grid && options.all_grid) ||
        (options.chain_size && !options.all_grid) ||
        (options.group_width && ((!ttt && (special || truth || n!=12)) || partition || options.verify=="all")) ||
        (!options.packed_gc.empty() && (!options.group_width || options.repeat!=1 || !options.diagnostic.empty())) ||
        (!options.prefix_report.empty() && (!options.group_width || options.repeat!=1)) ||
        ((options.chain_size || options.no_op_events) && !options.step_log.empty()) ||
        ((options.projection_grid||options.all_grid) &&
            (stress || options.bounded || !options.diagnostic.empty() || options.fused)) ||
        (!options.step_log.empty() && (!special || !options.diagnostic.empty() || options.repeat!=1)) ||
        (!options.prefix_log.empty() && ((!life_run && !rel) || options.verify!="sample")) ||
        (options.node_limit && (options.node_limit<2 || options.node_limit>(1u<<28))))
        throw std::runtime_error("invalid run options");
    auto p=truth?truth_program():ttt?cube(n,options.pins,options.group_width?options.group_width:8,crosses):
        life_run?life(n,stream_life,forward_projection):
        apply_run?imported_apply(options.files,n,apply_op):stress?long_session():fixture?mixed_fixture(n):rel?relation(options.files,workload=="next",options.fused):
        options.group_width?grouped_queens(options.group_width):queens(n,prefix_order,prefix_depth,row_stars);
    if (rel) n=p.fields/2;
    if (compact_binary_nodes) p.count_large=p.count_on_demand=p.compact_binary_nodes=true;
    if (!options.gc_steps.empty() && (!options.gc_steps.front() || options.gc_steps.back()>=p.commands.size()))
        throw std::runtime_error("GC steps must follow a completed nonfinal operation");
    if (p.count_large && (!options.all_grid || !options.verify.empty()))
        throw std::runtime_error("expanded counts require cooperative execution and use the exact reference count for validation");
    if ((!options.operand_log.empty() && (!p.packed() || p.domain!=256 || options.repeat!=1 ||
         options.capture_step>=p.commands.size() || options.capture_field>=p.fields)) ||
        (options.label_metrics && !p.packed()))
        throw std::runtime_error("invalid packed label diagnostics");
    Engine engine(argv[1], p, options);
    double setup = ms(start);
    std::vector<Engine::Run> runs;
    Word partition_total = 0;
    auto prefixes=prefix_depth?queens_prefixes(n,prefix_depth):std::vector<std::vector<Id>>{};
    const Id trials=prefix_depth?prefixes.size():partition?n:options.repeat;
    for (Id trial = 0; trial < trials; ++trial) {
        const Id weight=prefix_depth?set_queens_prefix(p,prefixes[trial]):1;
        if (!weight) continue;
        if (partition) p.inputs.front().second = trial + 1;
        runs.push_back(engine.run(p));
        if (runs.back().report.error) break;
        partition_total += weight * runs.back().report.solutions;
        if (options.limit_diagnostics && (prefix_depth || partition) &&
            (trial==0 || (trial+1)%32==0 || trial+1==trials))
            std::cerr << "NDD_PROGRESS completed_prefixes=" << trial+1 << " total_prefixes=" << trials
                      << " partial_count=" << partition_total << '\n';
    }
    size_t measured_bytes = engine.bytes;
    double checked_ms = 0;
    auto validation = Clock::now();
    if (truth) verify_truth(engine,p,runs.back().report,options.bounded);
    else if (fixture) {
        if (runs.back().report.error) throw std::runtime_error("mixed truth operation failed");
        verify_fixture(engine,p);
    } else {
        // OEIS A000170, starting at n=8.
        constexpr Word answers[]{92,352,724,2680,14200,73712,365596,2279184,14772512,95815104,666090624,
            4968057848,39029188884,314666222712,2691008701644,24233937684440,227514171973736,
            2207893435808352,22317699616364044,234907967154122528};
        constexpr Word cube_answers[]{529,957,5293,13926,56321,136288};
        Word expected=life_run||apply_run||rel?0:stress?1024:ttt?
            (crosses==22?9734400:cube_answers[(n-54)/2]):
            answers[n-8];
        std::string expected_text=apply_run?apply_expected:std::to_string(expected);
        if (rel) {
            ModelCount combinations{{1}};
            for (Id k=1;k<=n/2;++k) {
                combinations=combinations.times(n+1-k);
                divide_count(combinations,k);
            }
            expected_text=count_decimal(combinations);
        }
        for (const auto& r : runs) {
            if (r.report.error) continue;
            auto actual=p.count_large?count_decimal(r.exact):std::to_string(r.report.solutions);
            if (r.report.completed!=p.commands.size() ||
                (!partition && !prefix_depth && !(life_run && n>7) && actual!=expected_text))
                throw std::runtime_error("incorrect final result at N="+std::to_string(n)+
                                         ": observed "+actual+", expected "+expected_text);
        }
        if ((partition || prefix_depth) && !runs.back().report.error && partition_total != expected)
            throw std::runtime_error("incorrect combined partition result at N=" + std::to_string(n));
        if (!runs.back().report.error && !options.verify.empty()) {
            if (ttt) verify_cube(engine,p);
            else if (special) verify_mixed(engine,p,life_run);
            else if (options.verify == "all") verify_exhaustive(engine,p);
            else verify_samples(engine,p);
        }
    }
    if (!options.prefix_report.empty() && !runs.back().report.error) packed_prefix_report(engine,p,runs.back());
    if (!options.operand_log.empty() && !runs.back().report.error) packed_operand_report(engine,runs.back());
    if (engine.element_sizes[6] && !options.verify.empty() && !runs.back().report.error)
        verify_label_pool(engine,runs.back().distinct_labels);
    if (!options.packed_gc.empty() && !runs.back().report.error) verify_packed_gc(engine,p,runs.back());
    if (truth || fixture || !options.verify.empty()) checked_ms = ms(validation);
    auto closing = Clock::now();
    engine.close();
    double cleanup = ms(closing);
    for (size_t i=0; i<runs.size(); ++i) {
        const auto& run = runs[i];
        const auto& r = run.report;
        std::cout << n << ',' << p.domain << ',' << options.blocks << ',' << options.cutoff << ',' << options.threads << ','
                  << i+1 << ',' << (p.count_large&&!r.error?count_decimal(run.exact):std::to_string(r.solutions))
                  << ',' << r.error << ',' << r.completed << ',' << r.fail_step << ','
                  << r.fail_field << ',' << r.nodes << ',' << r.cached_pairs << ',' << r.peak_queue << ','
                  << r.peak_pending << ',' << setup << ',' << run.wall << ',' << run.submit << ',' << run.build << ','
                  << run.apply << ',' << run.count << ',' << cleanup << ',' << checked_ms << ',' << measured_bytes << ','
                  << engine.free_bytes << ',' << engine.driver << ',' << engine.element_sizes[0] << ','
                  << engine.element_sizes[1] << ',' << engine.element_sizes[2] << ',' << engine.host.unique_cap << ','
                  << engine.host.cache_cap << ',';
        size_t uploads=p.commands.size()*sizeof(Instruction)+p.truth.size();
        if (p.packed()) uploads+=sizeof(WideState)+p.initial_roots.size()*sizeof(Id)+
            p.initial_nodes.size()*sizeof(WideNode)+p.initial_edges.size()*engine.element_sizes[4];
        else uploads+=sizeof(State)+p.inputs.size()*sizeof(Input)+p.binary.size()*engine.element_sizes[0];
        uploads+=engine.keep.size()*sizeof(Id);
        std::cout << uploads << ',' << (p.packed()?sizeof(WideReport):sizeof(Report))
            +(p.count_large&&!r.error?sizeof(ModelCount):0);
        if (p.packed()) std::cout << ',' << run.wide_edges << ',' << run.wide_peak_edges;
        if (special) {
            for (double time:run.op_times) std::cout << ',' << time;
            Id copies=p.domain==256?5:2+!p.inputs.empty()+!p.binary.empty()+!p.truth.empty();
            std::cout << ',' << run.gc_ms << ',' << run.collections << ',' << run.recovered_nodes
                      << ',' << run.peak_live << ',' << run.gc_recovered_errors << ',' << run.gc_readback
                      << ',' << copies+!engine.keep.empty() << ',' << 1+(run.gc_readback!=0);
        }
        if (options.time_dispatch) std::cout << ',' << run.dispatch;
        if (options.label_metrics) std::cout << ',' << run.distinct_labels << ',' << run.value_bytes;
        std::cout << '\n';
    }
    if (partition && !runs.back().report.error)
        std::cerr << "NDD_TOTAL n=" << n << " first_row_partitions=" << runs.size()
                  << " solutions=" << partition_total << '\n';
    if (prefix_depth && !runs.back().report.error)
        std::cerr << "NDD_TOTAL n=" << n << " prefix_depth=" << prefix_depth << " partitions=" << runs.size()
                  << " solutions=" << partition_total << '\n';
    return (runs.back().report.error && !options.bounded) ? 1 : 0;
} catch (const std::exception& error) {
    std::cerr << error.what() << '\n';
    return 2;
}
