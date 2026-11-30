#pragma once

#include <algorithm>
#include <array>
#include <tuple>
#include <vector>

enum class tictactoe_layout { original, localized, octants };

inline int octant_position(int position)
{
    const int x = position / 16;
    const int y = position / 4 % 4;
    const int z = position % 4;
    return ((x & 2) << 4) | ((y & 2) << 3) | ((z & 2) << 2)
        | ((x & 1) << 2) | ((y & 1) << 1) | (z & 1);
}

inline void order_lines(std::vector<std::array<int, 4>>& lines, tictactoe_layout layout, int field_width)
{
    for (auto& line : lines) {
        if (layout == tictactoe_layout::octants) {
            for (int& position : line) position = octant_position(position);
            std::sort(line.begin(), line.end());
        }
    }
    const auto priority = [field_width](const auto& line) {
        int fields = 1;
        for (std::size_t i = 1; i < line.size(); ++i) {
            fields += line[i - 1] / field_width != line[i] / field_width;
        }
        return std::tuple{fields, line.back() - line.front(), line};
    };
    std::sort(lines.begin(), lines.end(), [&](const auto& left, const auto& right) {
        return priority(left) < priority(right);
    });
}

template <typename Adapter>
typename Adapter::dd_t fixed_cross_count(Adapter& adapter, int crosses,
                                         const std::array<bool, 64>& fixed)
{
    const int free_cells = std::count(fixed.begin(), fixed.end(), false);
    if (crosses > free_cells) return adapter.bot();

    const auto zero = adapter.build_node(false);
    std::vector<typename Adapter::build_node_t> states(crosses + 1, zero);
    states[crosses] = adapter.build_node(true);

    int suffix_free = 0;
    int previous_min = crosses;
    int previous_max = crosses;
    for (int level = static_cast<int>(fixed.size()) - 1; level >= 0; --level) {
        const bool free = !fixed[level];
        suffix_free += free;
        // Keep states reachable from the prefix that can still accept a suffix.
        const int minimum = std::max(0, crosses - suffix_free);
        const int maximum = std::min(crosses, free_cells - suffix_free);
        for (int count = minimum; count <= maximum; ++count) {
            const auto low = count >= previous_min ? states[count] : zero;
            const auto high = free && count < previous_max ? states[count + 1] : zero;
            states[count] = adapter.build_node(level, low, high);
        }
        previous_min = minimum;
        previous_max = maximum;
    }
    return adapter.build();
}

// The cardinality constraint already fixes the prescribed O cells, so the
// line only needs the literals whose values are still free.
template <typename Adapter>
typename Adapter::dd_t compact_not_winning(Adapter& adapter, const std::array<int, 4>& line,
                                          const std::array<bool, 64>& fixed)
{
    auto has_cross = adapter.bot();
    auto has_circle = adapter.bot();
    const bool has_fixed_circle = std::any_of(line.begin(), line.end(), [&](int position) {
        return fixed[position];
    });
    for (int position : line) {
        if (fixed[position]) continue;
        has_cross |= adapter.ithvar(position);
        if (!has_fixed_circle) has_circle |= adapter.nithvar(position);
    }
    if (!has_fixed_circle) has_cross &= has_circle;
    return has_cross;
}
