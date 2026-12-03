// Query a prebuilt compact N-Queens NDD via the pinned native batch API.
// Timings include predicate construction, batch AND and reading all satcounts.
#include "pndd.h"
#include "query_workload.h"
#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdlib>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

static pndd_handle checked(pndd_engine* e, pndd_handle h)
{
    if (h == PNDD_INVALID) throw std::runtime_error(pndd_error(e));
    return h;
}

static pndd_handle fold(pndd_engine* e, pndd_op op, pndd_handle a, pndd_handle b)
{
    auto r = checked(e, pndd_apply(e, op, a, b));
    pndd_release(e, a);
    pndd_release(e, b);
    return r;
}

int main(int argc, char** argv) try {
    auto started = std::chrono::steady_clock::now();
    if (argc != 3 && argc != 4 && argc != 5)
        throw std::runtime_error("usage: cpu_control BDD|BITSET workers [1|8|32|64|reuse [cache]]");
    auto batches = query_workload(argc >= 4 ? argv[3] : "64");
    bool cache = argc == 5 && std::string(argv[4]) == "cache";
    if (argc == 5 && !cache) throw std::runtime_error("unknown CPU cache mode");
    std::string name = argv[1];
    if (name != "BDD" && name != "BITSET") throw std::runtime_error("unknown backend");
    constexpr unsigned n = Board;
    auto config = pndd_default_config();
    config.workers = std::stoul(argv[2]);
    pndd_field fields[n];
    for (auto& f : fields) f = {3, name == "BDD" ? PNDD_BDD : PNDD_BITSET};
    auto* e = pndd_open(&config, fields, n);
    if (!e) throw std::runtime_error(pndd_error(nullptr));
    auto opened = std::chrono::steady_clock::now();
    // For N=8 all three-bit row-domain constraints are tautologies.
    auto root = pndd_constant(e, 1);
    for (unsigned i = 0; i < n; ++i) {
        for (unsigned j = i+1; j < n; ++j) {
            auto forbidden = pndd_constant(e, 0);
            for (unsigned a = 0; a < n; ++a) {
                for (unsigned b = 0; b < n; ++b) {
                    if (a != b && std::abs(int(a)-int(b)) != int(j-i)) continue;
                    auto term = fold(e, PNDD_AND, pndd_value(e, i, a), pndd_value(e, j, b));
                    forbidden = fold(e, PNDD_OR, forbidden, term);
                }
            }
            root = fold(e, PNDD_AND, root, checked(e, pndd_not(e, forbidden)));
            pndd_release(e, forbidden);
        }
    }
    if (pndd_satcount(e,root) != 92) throw std::runtime_error("incorrect input graph");
    auto built = std::chrono::steady_clock::now();
    struct Row {
        std::vector<pndd_handle> roots;
        std::vector<double> counts;
        double ms{};
        unsigned unique{}, hits{}, duplicate{};
    };
    std::vector<Row> rows;
    std::array<pndd_handle,64> memo{};
    std::array<double,64> memo_counts{};
    std::array<bool,64> seen{};
    auto ms = [](auto start, auto end) { return std::chrono::duration<double,std::milli>(end-start).count(); };
    for (const auto& batch : batches) {
        Row row;
        auto start = std::chrono::steady_clock::now();
        std::vector<pndd_handle> left, right, result;
        std::vector<size_t> queries;
        std::array<bool,64> scheduled{};
        for (size_t position = 0; position < batch.keys.size(); ++position) {
            unsigned key = batch.keys[position];
            if (scheduled[key]) ++row.duplicate;
            else if (seen[key]) ++row.hits;
            else ++row.unique;
            if (!cache || (!scheduled[key] && !seen[key])) {
                queries.push_back(position);
                left.push_back(root);
                right.push_back(checked(e, pndd_value(e, key/n, key%n)));
            }
            scheduled[key] = true;
        }
        result.resize(queries.size());
        row.roots.resize(batch.keys.size());
        row.counts.resize(batch.keys.size());
        if (!queries.empty() && !pndd_apply_batch(e, PNDD_AND, left.data(), right.data(), queries.size(), result.data()))
            throw std::runtime_error(pndd_error(e));
        for (size_t i = 0; i < queries.size(); ++i) {
            size_t position = queries[i];
            unsigned key = batch.keys[position];
            row.roots[position] = result[i];
            row.counts[position] = pndd_satcount(e, result[i]);
            if (cache) {
                memo[key] = result[i];
                memo_counts[key] = row.counts[position];
            }
            pndd_release(e, right[i]);
        }
        if (cache) for (size_t i = 0; i < batch.keys.size(); ++i) {
            unsigned key = batch.keys[i];
            row.roots[i] = memo[key];
            row.counts[i] = memo_counts[key];
        }
        for (size_t i = 0; i < seen.size(); ++i) seen[i] = seen[i] || scheduled[i];
        row.ms = ms(start, std::chrono::steady_clock::now());
        rows.push_back(std::move(row));
    }
    auto finished = std::chrono::steady_clock::now();

    auto queens = queen_placements();
    if (queens.size() != 92) throw std::runtime_error("wrong oracle count");
    std::array<bool,64> checked_keys{};
    for (size_t i = 0; i < batches.size(); ++i) {
        const auto& row = rows[i];
        for (size_t j = 0; j < batches[i].keys.size(); ++j) {
            unsigned key = batches[i].keys[j];
            auto expected = std::count_if(queens.begin(), queens.end(), [key](unsigned q){ return has_queen(q,key); });
            if (row.counts[j] != expected) throw std::runtime_error("CPU per-cell counts differ");
            if (!cache || !checked_keys[key]) for (unsigned q : queens) {
                uint64_t fields[n];
                for (unsigned k = 0; k < n; ++k) fields[k] = (q >> (3*k)) & 7;
                if (pndd_evaluate(e, row.roots[j], fields, n) != has_queen(q,key))
                    throw std::runtime_error("CPU query root membership differs");
            }
            checked_keys[key] = true;
        }
    }
    auto closing = std::chrono::steady_clock::now();
    if (cache) {
        for (unsigned key = 0; key < 64; ++key) if (seen[key]) pndd_release(e, memo[key]);
    } else {
        for (const auto& row : rows)
            for (auto handle : row.roots) pndd_release(e, handle);
    }
    pndd_release(e, root);
    pndd_close(e);
    double cleanup_ms = ms(closing, std::chrono::steady_clock::now());
    for (size_t i = 0; i < batches.size(); ++i) {
        const auto& row = rows[i];
        std::cout << name << ',' << config.workers << ',';
        if (argc == 3) {
            std::cout << row.ms << '\n';
        } else {
            std::cout << batches[i].name << ',' << batches[i].keys.size() << ','
                      << ms(started,opened) << ',' << ms(opened,built) << ',' << ms(started,finished) << ','
                      << row.ms << ',' << row.unique << ',' << row.hits << ',' << row.duplicate << ',' << cleanup_ms << '\n';
        }
    }
    return 0;
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
