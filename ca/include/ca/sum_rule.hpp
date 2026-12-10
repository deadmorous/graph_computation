/** @file
 * @brief Rules mapping the sum over a Moore neighborhood to the next cell state.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "ca/field.hpp"
#include "ca/host_device.hpp"

#include <cstdint>
#include <vector>


namespace ca {

/// Map entry meaning "the cell keeps its current state".
/// Never a valid state, since `state_count` is at most 255.
inline constexpr State NoChange = 255;

/// Rule of a sum-based cellular automaton.
///
/// Cell states are `0 .. state_count-1`. The next state of a cell is looked up
/// in a map by the sum of states over its neighborhood: the 8 surrounding
/// cells, plus the cell itself if `count_self` is set. A map entry is either
/// the next state or `NoChange`.
///
/// `map9` is used for inner cells (and for all cells on a torus); `map6` and
/// `map4` are used for edge and corner cells of a rectangular field.
struct SumRule final
{
    uint8_t state_count{2};
    bool count_self{false};
    std::vector<State> map9;
    std::vector<State> map6;
    std::vector<State> map4;

    auto operator==(const SumRule&) const noexcept -> bool = default;
};

/// Number of map entries needed for a neighborhood of `neighborhood_size`
/// cells (9, 6 or 4, including the cell itself), i.e. the maximum sum plus one.
auto required_map_size(
    uint8_t state_count, bool count_self, int neighborhood_size) noexcept
    -> size_t;

/// Throws `std::invalid_argument` unless `rule` can be used on a field
/// with the given topology: `state_count` is not 0, the maps needed
/// for the topology are long enough, and each map entry is either `NoChange`
/// or a valid state. Maps not needed for the topology are not checked.
auto validate(const SumRule& rule, Topology topology) -> void;

/// The flipped twin of `rule`: states `v -> state_count-1-v` and sums
/// `s -> S-s` (S the maximum sum), i.e. `f'(s) = flip(f(S-s))`, NoChange
/// staying NoChange. Running the twin from the flipped initial state gives the
/// flipped evolution. Flips each non-empty map, cut to its required size.
auto flip(const SumRule& rule) -> SumRule;

struct CanonicalRule final
{
    SumRule rule;

    /// Whether `rule` is the flip of the given rule (false for rules that
    /// are their own twins).
    bool flipped{};
};

/// The canonical one of `rule` and its flipped twin: the smaller of the two
/// by their maps (`map9`, then `map6`, `map4`), compared lexicographically
/// with NoChange after all states. Maps are cut to their required sizes.
auto canonical(const SumRule& rule) -> CanonicalRule;

/// The next state of a cell whose current state is `state` and whose
/// neighborhood sum is `sum`. The sum must be a valid index in `map`.
CA_HOST_DEVICE inline auto next_state(
    const State* map, State state, int sum) noexcept -> State
{
    auto mapped = map[sum];
    return mapped == NoChange ? state : mapped;
}

} // namespace ca
