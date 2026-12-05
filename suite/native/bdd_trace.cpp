#include "common/bdd_trace.h"

#if defined(TRACE_CUDD)
#include "backends/native/cudd/adapter.h"
using Adapter = cudd_bcdd_adapter;
#elif defined(TRACE_SYLVAN)
#include "backends/native/sylvan/adapter.h"
using Adapter = sylvan_bcdd_adapter;
#elif defined(TRACE_OXIDD)
#include "backends/native/oxidd/adapter.h"
using Adapter = oxidd_bdd_adapter;
#endif

#include <chrono>
#include <exception>
#include <numeric>

namespace {
using namespace bdd_trace;
using Dd = Adapter::dd_t;
using Clock = std::chrono::steady_clock;

void export_root(Adapter& adapter, const Trace& trace, const std::filesystem::path& path, const Dd& root,
                 bool hashed)
{
#if defined(TRACE_CUDD)
    auto split = [](DdNode* edge) {
        auto* node = Cudd_Regular(edge);
        const bool negated = Cudd_IsComplement(edge);
        return std::make_tuple(Cudd_NodeReadIndex(node), Cudd_NotCond(Cudd_E(node), negated),
                               Cudd_NotCond(Cudd_T(node), negated));
    };
    export_graph(path, root.getNode(), adapter.bot().getNode(), adapter.top().getNode(),
                 trace.order, [](DdNode* edge) { return reinterpret_cast<uintptr_t>(edge); }, split, hashed);
#elif defined(TRACE_SYLVAN)
    export_graph(path, root, adapter.bot(), adapter.top(), trace.order,
                 [](const Dd& f) { return f.GetBDD(); },
                 [](const Dd& f) { return std::make_tuple(f.TopVar(), f.Else(), f.Then()); }, hashed);
#else
    export_graph(path, root, adapter.bot(), adapter.top(), trace.order,
                 [](const Dd& f) { return f; },
                 [](const Dd& f) {
                     auto [high, low] = f.cofactors();
                     return std::make_tuple(f.node_level().value(), std::move(low), std::move(high));
                 }, hashed);
#endif
}

Dd rename(Adapter& adapter, const Dd& f, const std::vector<Index>& args, size_t fields)
{
#if defined(TRACE_CUDD)
    std::vector<int> map(fields);
    std::iota(map.begin(), map.end(), 0);
    for (size_t i = 1; i < args.size(); i += 2) map.at(args[i]) = args[i + 1];
    auto sorted = map;
    std::sort(sorted.begin(), sorted.end());
    if (std::adjacent_find(sorted.begin(), sorted.end()) == sorted.end()) return f.Permute(map.data());
    std::vector<Dd> replacements;
    replacements.reserve(map.size());
    for (int target : map) replacements.push_back(adapter.ithvar(target));
    return f.VectorCompose(replacements);
#elif defined(TRACE_SYLVAN)
    (void)fields;
    sylvan::BddMap map;
    for (size_t i = 1; i < args.size(); i += 2) map.put(args[i], adapter.ithvar(args[i + 1]));
    return f.Compose(map);
#else
    (void)fields;
    std::vector<std::pair<Index, Dd>> map;
    for (size_t i = 1; i < args.size(); i += 2) map.emplace_back(args[i], adapter.ithvar(args[i + 1]));
    return f.substitute(oxidd::bdd_substitution(map));
#endif
}

Dd and_abstract(Adapter& adapter, const Dd& a, const Dd& b, const std::vector<Index>& args)
{
    auto cube = adapter.cube(args.begin() + 2, args.end());
#if defined(TRACE_CUDD)
    return a.AndAbstract(b, cube);
#elif defined(TRACE_SYLVAN)
    return a.AndAbstract(b, sylvan::BddSet(cube));
#else
    return a.apply_exists(oxidd::util::boolean_operator::AND, b, cube);
#endif
}

Dd import(Adapter& adapter, const Graph& graph, const lib_bdd::var_map& levels)
{
    std::vector<Dd> nodes;
    nodes.reserve(graph.size());
    nodes.push_back(adapter.bot());
    if (graph.size() > 1) nodes.push_back(adapter.top());
    for (size_t i = 2; i < graph.size(); ++i) {
        const auto& node = graph[i];
        nodes.push_back(adapter.build_node(levels.at(node.level()), nodes[node.low()], nodes[node.high()]));
    }
    auto root = nodes.back();
    if (graph.size() > 2) adapter.build(); // Reset adapters' build reference.
    return root;
}

int replay(Adapter& adapter, const Trace& trace, const std::filesystem::path& output, bool hashed_export)
{
    std::map<Index, Dd> roots;
    BoundaryTiming boundary(trace);
    for (Index id = 0; id < trace.operations.size(); ++id) {
        boundary.before(id);
        const auto& inst = trace.operations[id];
        const auto& op = inst.op;
        const auto& args = inst.args;
        const auto root = [&](size_t i) -> const Dd& { return roots.at(args.at(i)); };
        const auto start = Clock::now();
        if (op == "release") {
            if (!roots.erase(args.at(0))) throw std::runtime_error("release of unknown root");
        } else if (op == "observe") {
            export_root(adapter, trace, output / (std::to_string(id) + ".bdd"), root(0), hashed_export);
        } else if (op == "equivalent") {
            const auto difference = adapter.apply_xor(root(0), root(1));
            export_root(adapter, trace, output / (std::to_string(id) + ".bdd"), difference, hashed_export);
        } else {
            auto result = [&]() -> Dd {
                if (op == "import") return import(adapter, read_graph(inst.path, trace.levels), trace.levels);
                if (op == "constant") return args.at(0) ? adapter.top() : adapter.bot();
                if (op == "literal") return args.at(1) ? adapter.ithvar(args.at(0)) : adapter.nithvar(args.at(0));
                if (op == "retain") return root(0);
                if (op == "and") return adapter.apply_and(root(0), root(1));
                if (op == "or") return adapter.apply_or(root(0), root(1));
                if (op == "xor") return adapter.apply_xor(root(0), root(1));
                if (op == "diff") return adapter.apply_diff(root(0), root(1));
                if (op == "not") return ~root(0);
                if (op == "exists") return adapter.exists(root(0), args.begin() + 1, args.end());
                if (op == "and_abstract") return and_abstract(adapter, root(0), root(1), args);
                if (op == "rename") return rename(adapter, root(0), args, trace.order.size());
                throw std::runtime_error("unsupported operation: " + op);
            }();
#if defined(TRACE_OXIDD)
            if (result.is_invalid()) throw std::runtime_error("OxiDD node allocation failed");
#endif
            roots.emplace(id, std::move(result));
        }
        const auto ns = std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now() - start).count();
        std::cout << id << ',' << op << ',' << ns << '\n';
    }
    boundary.save(output);
    return 0;
}
} // namespace

int main(int argc, char** argv) try {
    if (argc < 5 || argc > 6 || (argc == 6 && std::string(argv[5]) != "--hashed-export"))
        throw std::runtime_error("usage: bdd_trace TRACE OUTPUT_DIR MEMORY_MIB WORKERS [--hashed-export]");
    M = std::stoi(argv[3]);
    threads = std::stoi(argv[4]);
    if (M < 16 || threads < 1) throw std::runtime_error("invalid resource limits");
    enable_reordering = false;
    const auto trace = read_trace(argv[1]);
    Adapter adapter(trace.order.size());
    std::exception_ptr failure;
    const std::function<int()> run_trace = [&] {
        try {
            return replay(adapter, trace, argv[2], argc == 6);
        } catch (...) {
            failure = std::current_exception();
            return 1;
        }
    };
    std::cout << "op_id,operation,wall_ns\n";
#if defined(TRACE_SYLVAN)
    const int status = RUN(lace_lambda, &run_trace);
#elif defined(TRACE_OXIDD)
    const int status = adapter.run(run_trace);
#else
    const int status = run_trace();
#endif
    if (failure) std::rethrow_exception(failure);
    return status;
} catch (const std::exception& error) {
    std::cerr << error.what() << '\n';
    return 1;
}
