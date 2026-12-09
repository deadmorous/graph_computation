/** @file
 * @brief Parameters of a deterministic initial state of a cellular automaton.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "ca/initial_state.hpp"

#include "mpk/mix/struct_type_macro.hpp"

#include <cstdint>
#include <string>
#include <vector>


namespace gc_app {

/// The form of `ca::InitSpec` used in graphs (`gc` files): cells in the
/// region get random states drawn with the given weights, cells outside get
/// `outer_state`.
struct CaInitSpec final
{
    /// `whole`, `disk` or `square` (see `ca::InitRegion`).
    std::string region{"whole"};

    uint32_t radius{};
    uint8_t outer_state{};

    /// Weight of each state `0 .. weights.size()-1`. Empty means weight 1
    /// for each state of the automaton.
    std::vector<uint32_t> weights;

    auto operator==(const CaInitSpec&) const noexcept -> bool = default;
};

MPKMIX_STRUCT_TYPE(CaInitSpec, region, radius, outer_state, weights);

/// The `ca::InitSpec` for an automaton with `state_count` states.
/// Throws `std::invalid_argument` for an unknown region or if the result is
/// not valid for `state_count` (see `ca::validate()`).
auto to_ca_init_spec(const CaInitSpec& spec, uint8_t state_count)
    -> ca::InitSpec;

} // namespace gc_app
