/** @file
 * @brief TODO: Brief docstring.
 *
 * TODO: More documentation here
 *
 * Copyright (C) 2025 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "ca/field.hpp"
#include "ca/sum_rule.hpp"

#include "mpk/mix/struct_type_macro.hpp"

#include <cstdint>
#include <vector>


namespace gc_app {

struct Cell2dRules final
{
    uint8_t state_count{2};
    int8_t min_state{0};
    bool tor{true};
    bool count_self{false};
    std::vector<int8_t> map9{ 0, 0, -128, 1, 0, 0, 0, 0, 0 };
    std::vector<int8_t> map6{ 0, 0, -128, 1, 0, 0 };
    std::vector<int8_t> map4{ 0, 0, -128, 1 };

    auto operator==(const Cell2dRules&) const noexcept -> bool = default;
};
MPKMIX_STRUCT_TYPE(
    Cell2dRules,
    state_count, min_state, tor, count_self, map9, map6, map4);

/// Converts rules into an equivalent `ca::SumRule`. The `ca` library has no
/// `min_state`: its states are `0 .. state_count-1`. A field evolves under
/// `rules` exactly as the field with states shifted by `-rules.min_state`
/// evolves under the result, shifted back.
///
/// Map indices are neighborhood sums offset by `min_state` times the
/// neighborhood size (9, 6 or 4), and map values are states, so both are
/// shifted. Throws `std::invalid_argument` if a map value is neither a valid
/// state nor `NoChange`, or if a map entry reachable after the shift is missing
/// in the original map (the original rules would fail with an out-of-range sum
/// on such a neighborhood). Maps not used by the topology (`map6` and `map4`
/// on a torus) are left empty.
auto to_ca_rule(const Cell2dRules& rules) -> ca::SumRule;

auto ca_topology(const Cell2dRules& rules) -> ca::Topology;

} // namespace gc_app
