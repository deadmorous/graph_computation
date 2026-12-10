/** @file
 * @brief Rules mapping the sum over a Moore neighborhood to the next cell state.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/sum_rule.hpp"

#include <algorithm>
#include <format>
#include <stdexcept>
#include <string_view>
#include <tuple>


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

namespace {

auto flip_map(const std::vector<State>& map, uint8_t state_count, bool count_self,
              int neighborhood_size)
    -> std::vector<State>
{
    if (map.empty())
        return {};
    auto size = required_map_size(state_count, count_self, neighborhood_size);
    if (map.size() < size)
        throw std::invalid_argument(std::format(
            "SumRule: a map has {} entries, at least {} required", map.size(), size));
    auto result = std::vector<State>(size);
    auto top = static_cast<State>(state_count - 1);
    for (size_t s=0; s<size; ++s)
    {
        auto v = map[size - 1 - s];
        result[s] = v == NoChange ? NoChange : static_cast<State>(top - v);
    }
    return result;
}

auto cut(const std::vector<State>& map, size_t size) -> std::vector<State>
{
    return map.empty()
        ? std::vector<State>{}
        : std::vector<State>(map.begin(),
                             map.begin() + static_cast<ptrdiff_t>(std::min(size, map.size())));
}

} // anonymous namespace

auto flip(const SumRule& rule) -> SumRule
{
    if (rule.state_count == 0)
        throw std::invalid_argument("SumRule: state_count is 0");
    return {
        .state_count = rule.state_count,
        .count_self = rule.count_self,
        .map9 = flip_map(rule.map9, rule.state_count, rule.count_self, 9),
        .map6 = flip_map(rule.map6, rule.state_count, rule.count_self, 6),
        .map4 = flip_map(rule.map4, rule.state_count, rule.count_self, 4)
    };
}

auto canonical(const SumRule& rule) -> CanonicalRule
{
    auto twin = flip(rule);
    auto n = rule.state_count;
    auto cs = rule.count_self;
    auto self = SumRule{
        .state_count = n,
        .count_self = cs,
        .map9 = cut(rule.map9, required_map_size(n, cs, 9)),
        .map6 = cut(rule.map6, required_map_size(n, cs, 6)),
        .map4 = cut(rule.map4, required_map_size(n, cs, 4))
    };
    // NoChange (255) is greater than every state, so plain byte order puts
    // it after all states.
    auto key = [](const SumRule& r) { return std::tie(r.map9, r.map6, r.map4); };
    if (key(twin) < key(self))
        return { .rule = std::move(twin), .flipped = true };
    return { .rule = std::move(self), .flipped = false };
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
