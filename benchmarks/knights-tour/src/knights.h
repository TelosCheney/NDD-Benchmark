// Open Knight's Tour from bdd-benchmark b29ff3c, with the current runner.
#pragma once

#include "common/adapter.h"

int knight_rows = 4;
int knight_cols = 3;

inline int rows() { return knight_rows; }
inline int cols() { return knight_cols; }


constexpr int row_moves[8]    = { -2, -2, -1, -1,  1,  1,  2,  2 };
constexpr int column_moves[8] = { -1,  1, -2,  2, -2,  2, -1,  1 };

bool is_legal_move(int r_from, int c_from, int r_to, int c_to)
{
  for (int idx = 0; idx < 8; idx++) {
    if (r_from + row_moves[idx] == r_to &&
        c_from + column_moves[idx] == c_to) {
      return true;
    }
  }
  return false;
}

class knight_options {
public:
    static constexpr std::string_view name = "Knight's Tour";
    static constexpr std::string_view args = "n:";
    static constexpr std::string_view help_text = "        -n size        Repeat for a rectangular board";
    static inline int dimensions = 0;
    static bool parse_input(int flag, const char* arg) {
        if (flag != 'n' || dimensions >= 2) return true;
        const int size = std::stoi(arg);
        if (size <= 0 || size > 12) return true;
        if (dimensions++ == 0) knight_rows = knight_cols = size;
        else knight_cols = size;
        return false;
    }
};

// Use binary positions and apply the no-revisit constraints as each step is added.
template <typename Adapter>
typename Adapter::dd_t binary_tours(Adapter& adapter, int cells, int bits) {
    using DD = typename Adapter::dd_t;
    std::vector<std::vector<DD>> position(cells);
    for (int step = 0; step < cells; ++step) {
        position[step].reserve(cells);
        for (int square = 0; square < cells; ++square) {
            auto choice = adapter.top();
            for (int bit = bits - 1; bit >= 0; --bit) {
                const int var = step * bits + bit;
                choice &= (square & (1 << bit)) ? adapter.ithvar(var) : adapter.nithvar(var);
            }
            position[step].push_back(std::move(choice));
        }
    }
    auto paths = adapter.top();
    for (int step = 1; step < cells; ++step) {
        auto transition = adapter.bot();
        for (int src = 0; src < cells; ++src) {
            auto destinations = adapter.bot();
            for (int dst = 0; dst < cells; ++dst) {
                if (is_legal_move(src / cols(), src % cols(), dst / cols(), dst % cols()))
                    destinations |= position[step][dst];
            }
            transition |= position[step - 1][src] & destinations;
        }
        paths &= transition;
        for (int earlier = 0; earlier + 1 < step; ++earlier) {
            auto equal = adapter.top();
            for (int bit = 0; bit < bits; ++bit) {
                equal &= adapter.apply_xnor(adapter.ithvar(earlier * bits + bit),
                                             adapter.ithvar(step * bits + bit));
            }
            paths = adapter.apply_diff(paths, equal);
        }
        if (paths == adapter.bot()) break;
    }
    return paths;
}

template <typename Adapter>
int run_knights(int argc, char** argv) {
    if (parse_input<knight_options>(argc, argv)) return 2;
    const int cells = rows() * cols();
    const int bits = cells == 1 ? 1 : ilog2(cells - 1) + 1;
    const int variables = cells * bits;
    return run<Adapter>("knights-tour", variables, [&](Adapter& adapter) {
        const auto start = now();
        auto paths = adapter.ithvar(0);
        if (cells > 1) paths = binary_tours(adapter, cells, bits);
        const auto constructed = now();
        const auto count = adapter.satcount(paths);
        const auto counted = now();
        std::cout << json::field("final size (nodes)") << json::value(adapter.nodecount(paths))
                  << json::comma << json::endl
                  << json::field("satcount") << json::brace_open << json::endl
                  << json::field("result") << json::value(count) << json::comma << json::endl
                  << json::field("time (ms)") << json::value(duration_ms(constructed, counted)) << json::endl
                  << json::brace_close << json::comma << json::endl
                  << json::field("total time (ms)") << json::value(duration_ms(start, counted))
                  << json::endl;
        return 0;
    });
}
