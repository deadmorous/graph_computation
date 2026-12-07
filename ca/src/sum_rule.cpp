/** @file
 * @brief Rules mapping the sum over a Moore neighborhood to the next cell state.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/sum_rule.hpp"

#include <format>
#include <stdexcept>
#include <string_view>


namespace ca {

namespace {

auto validate_map(
    const std::vector<State>& map,
    std::string_view name,
    uint8_t state_count,
    bool count_self,
    int neighborhood_size) -> void
{
    auto required = required_map_size(state_count, count_self, neighborhood_size);
    if (map.size() < required)
        throw std::invalid_argument(std::format(
            "SumRule: {} has {} entries, at least {} required",
            name, map.size(), required));

    for (size_t i=0; i<map.size(); ++i)
    {
        auto v = map[i];
        if (v != NoChange && v >= state_count)
            throw std::invalid_argument(std::format(
                "SumRule: {}[{}] = {} is neither a valid state nor NoChange",
                name, i, int{v}));
    }
}

} // anonymous namespace


auto required_map_size(
    uint8_t state_count, bool count_self, int neighborhood_size) noexcept
    -> size_t
{
    if (state_count == 0)
        return 0;
    auto counted_cells = count_self ? neighborhood_size : neighborhood_size - 1;
    return size_t(state_count - 1) * counted_cells + 1;
}

auto validate(const SumRule& rule, Topology topology) -> void
{
    if (rule.state_count == 0)
        throw std::invalid_argument("SumRule: state_count is 0");

    validate_map(rule.map9, "map9", rule.state_count, rule.count_self, 9);
    if (topology == Topology::Rect)
    {
        validate_map(rule.map6, "map6", rule.state_count, rule.count_self, 6);
        validate_map(rule.map4, "map4", rule.state_count, rule.count_self, 4);
    }
}

} // namespace ca
