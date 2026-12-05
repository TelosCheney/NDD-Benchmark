#pragma once

#include <algorithm>
#include <array>
#include <chrono>
#include <iomanip>
#include <iostream>
#include <map>
#include <stdexcept>
#include <tuple>
#include <unordered_map>

#include "libbdd_parser.h"

namespace bdd_trace {

using Index = lib_bdd::node::ptr_type;
using Level = lib_bdd::node::var_type;
using Graph = lib_bdd::bdd;

inline Graph read_graph(const std::filesystem::path& path, const lib_bdd::var_map& levels)
{
    const auto length = std::filesystem::file_size(path);
    if (!length || length % lib_bdd::node::size() || length / lib_bdd::node::size() > std::numeric_limits<Index>::max())
        throw std::runtime_error("invalid lib-bdd file length: " + path.string());
    auto graph = lib_bdd::deserialize(path);
    if (graph.size() != length / lib_bdd::node::size())
        throw std::runtime_error("incomplete lib-bdd read: " + path.string());
    // The native McNet dumper writes its variable bound as the terminal
    // level. Upstream lib-bdd writes UINT16_MAX at the same two positions.
    const auto terminal_level = graph.front().level();
    for (Index i = 0; i < graph.size(); ++i) {
        const auto& n = graph[i];
        if (i < 2) {
            if (n.level() != terminal_level || n.low() != i || n.high() != i)
                throw std::runtime_error("invalid lib-bdd terminal: " + path.string());
            graph[i] = lib_bdd::node(i == 1);
            continue;
        }
        if (n.level() >= terminal_level || !levels.count(n.level()) ||
            n.low() >= i || n.high() >= i ||
            (!graph[n.low()].is_terminal() && levels.at(graph[n.low()].level()) <= levels.at(n.level())) ||
            (!graph[n.high()].is_terminal() && levels.at(graph[n.high()].level()) <= levels.at(n.level())))
            throw std::runtime_error("invalid lib-bdd node " + std::to_string(i) + ": " + path.string());
    }
    // The last node is the root. Isolated nonterminal components violate the file contract.
    std::vector<bool> reached(graph.size());
    reached.back() = true;
    for (size_t i = graph.size(); i-- > 2;) {
        if (!reached[i]) throw std::runtime_error("unreachable lib-bdd node: " + path.string());
        reached[graph[i].low()] = reached[graph[i].high()] = true;
    }
    return graph;
}

template<bool Buffered = false>
void write_graph(const std::filesystem::path& path, const Graph& graph)
{
    std::ofstream out(path, std::ios::binary);
    std::array<char, Buffered ? 64 * 1024 : 0> buffer;
    size_t used = 0;
    auto put = [&](Index value, unsigned bytes) {
        for (unsigned byte = 0; byte < bytes; ++byte) {
            const auto next = static_cast<char>(value >> (8 * byte));
            if constexpr (Buffered) {
                buffer[used++] = next;
                if (used == buffer.size()) {
                    out.write(buffer.data(), used);
                    used = 0;
                }
            } else {
                out.put(next);
            }
        }
    };
    for (const auto& node : graph) {
        put(node.level(), 2);
        put(node.low(), 4);
        put(node.high(), 4);
    }
    if constexpr (Buffered) {
        if (used) out.write(buffer.data(), used);
    }
    out.close();
    if (!out) throw std::runtime_error("could not write " + path.string());
}

template<bool Buffered, class Ref, class Split, class Find, class Save>
void export_graph_indexed(const std::filesystem::path& path, Ref root, const Ref& zero, const Ref& one,
                          const std::vector<Level>& order, Split split, Find find, Save save)
{
    Graph graph{lib_bdd::node(false), lib_bdd::node(true)};
    auto visit = [&](auto&& self, const Ref& ref) -> Index {
        if (ref == zero) return 0;
        if (ref == one) return 1;
        if (const Index old = find(ref)) return old;
        auto [level, low, high] = split(ref);
        const Index left = self(self, low), right = self(self, high);
        if (graph.size() == std::numeric_limits<Index>::max())
            throw std::runtime_error("export exceeds lib-bdd node limit");
        const Index index = graph.size();
        graph.emplace_back(order.at(level), left, right);
        save(ref, index);
        return index;
    };
    const auto result = visit(visit, root);
    if (result < 2) graph.resize(result + 1);
    write_graph<Buffered>(path, graph);
}

template<bool Buffered, class Ref, class Key, class Split, class IndexMap>
void export_graph_mapped(const std::filesystem::path& path, Ref root, const Ref& zero, const Ref& one,
                         const std::vector<Level>& order, Key key, Split split, IndexMap& ids)
{
    export_graph_indexed<Buffered>(path, root, zero, one, order, split, [&](const Ref& ref) {
        const auto found = ids.find(key(ref));
        return found == ids.end() ? Index{} : found->second;
    }, [&](const Ref& ref, Index index) { ids.emplace(key(ref), index); });
}

template<class Ref, class Key, class Split>
void export_graph(const std::filesystem::path& path, Ref root, const Ref& zero, const Ref& one,
                  const std::vector<Level>& order, Key key, Split split, bool hashed = false)
{
    if (hashed) {
        std::unordered_map<decltype(key(root)), Index> ids;
        export_graph_mapped<true>(path, root, zero, one, order, key, split, ids);
    } else {
        std::map<decltype(key(root)), Index> ids;
        export_graph_mapped<false>(path, root, zero, one, order, key, split, ids);
    }
}

struct Instruction {
    std::string op;
    std::vector<Index> args;
    std::filesystem::path path;
};

struct Trace {
    std::vector<Level> order;
    lib_bdd::var_map levels;
    std::vector<Instruction> operations;
};

// One import prefix, a computation with resident roots, then boundary exports.
class BoundaryTiming {
    using Clock = std::chrono::steady_clock;
    size_t first_{}, last_{};
    Clock::time_point imported_{}, solved_{};

public:
    explicit BoundaryTiming(const Trace& trace)
    {
        const auto& steps = trace.operations;
        while (first_ < steps.size() && steps[first_].op == "import") ++first_;
        last_ = steps.size();
        while (last_ > first_ && steps[last_ - 1].op == "observe") --last_;
        if (!first_ || first_ == last_ || last_ == steps.size() ||
            std::any_of(steps.begin() + first_, steps.begin() + last_, [](const Instruction& step) {
                return step.op == "import" || step.op == "observe" || step.op == "equivalent";
            })) first_ = last_ = steps.size();
    }

    void before(size_t step)
    {
        if (step == first_) imported_ = Clock::now();
        if (step == last_) solved_ = Clock::now();
    }

    void save(const std::filesystem::path& directory) const
    {
        if (first_ == last_) return;
        using Nanoseconds = std::chrono::nanoseconds;
        const auto finished = Clock::now();
        std::ofstream out(directory / "boundary.csv");
        out << "compute_wall_ns,export_wall_ns\n"
            << std::chrono::duration_cast<Nanoseconds>(solved_ - imported_).count() << ','
            << std::chrono::duration_cast<Nanoseconds>(finished - solved_).count() << '\n';
        out.close();
        if (!out) throw std::runtime_error("could not write boundary timings");
    }
};

inline Trace read_trace(const std::filesystem::path& path)
{
    std::ifstream in(path);
    std::string magic;
    unsigned count = 0;
    if (!(in >> magic >> count) || magic != "WARPDD_TRACE_V1" || count > lib_bdd::node::terminal_level)
        throw std::runtime_error("invalid trace header");
    Trace trace;
    for (unsigned i = 0; i < count; ++i) {
        unsigned level;
        if (!(in >> level) || level >= lib_bdd::node::terminal_level || !trace.levels.emplace(level, i).second)
            throw std::runtime_error("invalid or duplicate trace variable");
        trace.order.push_back(level);
    }
    std::string line;
    std::getline(in, line);
    if (line.find_first_not_of(" \t\r") != std::string::npos)
        throw std::runtime_error("unexpected characters after variable order");
    std::vector<bool> live;
    while (std::getline(in, line)) {
        std::istringstream row(line);
        Instruction inst;
        if (!(row >> inst.op)) continue;
        if (inst.op == "import") {
            std::string file;
            if (!(row >> std::quoted(file)) || file.empty())
                throw std::runtime_error("missing import file");
            inst.path = file;
        }
        row >> std::ws;
        while (!row.eof()) {
            Index arg;
            if (row.peek() == '-' || !(row >> arg)) throw std::runtime_error("invalid trace argument");
            inst.args.push_back(arg);
            row >> std::ws;
        }
        const auto& op = inst.op;
        const auto& args = inst.args;
        const bool binary = op == "and" || op == "or" || op == "xor" || op == "diff" ||
                            op == "and_abstract" || op == "equivalent";
        const bool unary = op == "not" || op == "exists" || op == "rename" ||
                           op == "retain" || op == "release" || op == "observe";
        const size_t refs = binary ? 2 : unary ? 1 : 0;
        const auto valid = [&](bool condition) {
            if (!condition)
                throw std::runtime_error("invalid " + op + " at operation " + std::to_string(live.size()));
        };
        if (refs) {
            valid(args.size() >= refs);
            for (size_t i = 0; i < refs; ++i) valid(args[i] < live.size() && live[args[i]]);
            if (op == "exists" || op == "and_abstract") {
                std::vector<bool> seen(count);
                for (size_t i = refs; i < args.size(); ++i) {
                    valid(args[i] < count && !seen[args[i]]);
                    seen[args[i]] = true;
                }
            } else if (op == "rename") {
                valid(args.size() % 2 == 1);
                std::vector<bool> seen(count);
                for (size_t i = 1; i < args.size(); i += 2) {
                    valid(args[i] < count && args[i+1] < count && !seen[args[i]]);
                    seen[args[i]] = true;
                }
            } else {
                valid(args.size() == refs);
            }
        } else if (op == "import") {
            valid(args.empty());
        } else if (op == "literal") {
            valid(args.size() == 2 && args[0] < count && args[1] <= 1);
        } else {
            valid(op == "constant" && args.size() == 1 && args[0] <= 1);
        }
        if (op == "release") live[args[0]] = false;
        live.push_back(op != "release" && op != "observe" && op != "equivalent");
        trace.operations.push_back(std::move(inst));
    }
    if (in.bad()) throw std::runtime_error("error reading trace");
    if (trace.operations.empty()) throw std::runtime_error("empty trace");
    return trace;
}

} // namespace bdd_trace
