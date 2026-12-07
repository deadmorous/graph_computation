/** @file
 * @brief Conversions of Cell2dRules.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "gc_app/types/cell2d_rules.hpp"

#include <format>
#include <stdexcept>
#include <string_view>


namespace gc_app {

namespace {

constexpr int8_t NoChange = -128;

auto convert_map(
    const std::vector<int8_t>& map,
    std::string_view name,
    const Cell2dRules& rules,
    int neighborhood_size) -> std::vector<ca::State>
{
    auto m = int{rules.min_state};
    auto k = int{rules.state_count};
    auto size = ca::required_map_size(
        rules.state_count, rules.count_self, neighborhood_size);

    // A zero-based sum s corresponds to the original sum s + counted*m, which
    // the original map stores at index s + counted*m - neighborhood_size*m.
    auto counted = rules.count_self ? neighborhood_size : neighborhood_size - 1;
    auto offset = (counted - neighborhood_size) * m;

    auto result = std::vector<ca::State>(size);
    for (size_t s=0; s<size; ++s)
    {
        auto index = static_cast<long>(s) + offset;
        if (index < 0 || static_cast<size_t>(index) >= map.size())
            throw std::invalid_argument(std::format(
                "Cell2dRules: {} has no entry at index {} "
                "(min_state {}, {} entries)",
                name, index, m, map.size()));

        auto v = map[index];
        if (v == NoChange)
        {
            result[s] = ca::NoChange;
            continue;
        }

        auto state = v - m;
        if (state < 0 || state >= k)
            throw std::invalid_argument(std::format(
                "Cell2dRules: {}[{}] = {} is out of range [{}, {}]",
                name, index, int{v}, m, m + k - 1));
        result[s] = static_cast<ca::State>(state);
    }
    return result;
}

} // anonymous namespace


auto to_ca_rule(const Cell2dRules& rules) -> ca::SumRule
{
    auto result = ca::SumRule{
        .state_count = rules.state_count,
        .count_self = rules.count_self,
        .map9 = convert_map(rules.map9, "map9", rules, 9),
        .map6 = {},
        .map4 = {}
    };
    if (!rules.tor)
    {
        result.map6 = convert_map(rules.map6, "map6", rules, 6);
        result.map4 = convert_map(rules.map4, "map4", rules, 4);
    }
    return result;
}

auto ca_topology(const Cell2dRules& rules) -> ca::Topology
{
    return rules.tor ? ca::Topology::Torus : ca::Topology::Rect;
}

} // namespace gc_app
