#pragma once

#include <cstdlib>
#include <stdexcept>
#include <string>
#include <vector>

constexpr unsigned Board = 8;
struct QueryBatch {
    const char* name;
    std::vector<unsigned> keys;
};

inline std::vector<QueryBatch> query_workload(const std::string& size)
{
    auto batch = [](const char* name, unsigned first, unsigned count) {
        QueryBatch result{name, {}};
        for (unsigned i = first; i < first + count; ++i)
            result.keys.push_back((21*i + 13) % 64);
        return result;
    };
    if (size == "reuse") {
        auto duplicate = batch("duplicate", 32, 16);
        auto prefix = duplicate.keys;
        duplicate.keys.insert(duplicate.keys.end(), prefix.begin(), prefix.end());
        return {batch("first", 0, 32), batch("partial", 16, 32),
                batch("repeat", 16, 32), duplicate};
    }
    unsigned count = std::stoul(size);
    if (count != 1 && count != 8 && count != 32 && count != 64)
        throw std::runtime_error("query size must be 1, 8, 32, 64 or reuse");
    return {batch("different", 0, count)};
}

inline std::vector<unsigned> queen_placements()
{
    std::vector<unsigned> placements;
    unsigned columns[Board];
    auto visit = [&](auto&& self, unsigned row, unsigned assignment) -> void {
        if (row == Board) {
            placements.push_back(assignment);
            return;
        }
        for (unsigned col = 0; col < Board; ++col) {
            bool legal = true;
            for (unsigned i = 0; i < row; ++i) {
                int distance = std::abs(int(col) - int(columns[i]));
                if (distance == 0 || distance == int(row - i)) { legal = false; break; }
            }
            if (legal) {
                columns[row] = col;
                self(self, row + 1, assignment | (col << (3 * row)));
            }
        }
    };
    visit(visit, 0, 0);
    return placements;
}

inline bool has_queen(unsigned assignment, unsigned key)
{
    return ((assignment >> (3 * (key / Board))) & 7) == key % Board;
}
