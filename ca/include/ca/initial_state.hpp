/** @file
 * @brief Deterministic initial states.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "ca/field.hpp"

#include <cstdint>
#include <span>
#include <vector>


namespace ca {

/// Where the random cells of an initial state are.
enum class InitRegion : uint8_t
{
    /// The whole field.
    Whole,

    /// Cells with `dx² + dy² <= radius²`, where `(dx, dy)` is the offset
    /// from the center cell `(width/2, height/2)`.
    Disk,

    /// Cells with `|dx| <= radius` and `|dy| <= radius`, i.e. a square of side
    /// `2*radius + 1` around the center cell.
    Square
};

/// Description of an initial state. Cells in the region get random states
/// drawn with the given weights, cells outside get `outer_state`.
///
/// Examples:
/// - uniform random fill with 3 states: `{Whole, 0, 0, {1, 1, 1}}`;
/// - sparse noise: `{Whole, 0, 0, {99, 1}}`;
/// - a single pixel of state 2 in the middle: `{Square, 0, 0, {0, 0, 1}}`;
/// - a random 5×5 patch: `{Square, 2, 0, {1, 1}}`;
/// - a random disk of radius 10: `{Disk, 10, 0, {1, 1}}`.
struct InitSpec final
{
    InitRegion region{InitRegion::Whole};
    uint32_t radius{};
    State outer_state{};

    /// Weight of each state `0 .. weights.size()-1` for cells in the region.
    /// At least one weight must be positive, and their sum must fit into
    /// `uint32_t`.
    std::vector<uint32_t> weights{1, 1};

    auto operator==(const InitSpec&) const noexcept -> bool = default;
};

/// Throws `std::invalid_argument` unless `spec` describes states of
/// an automaton with `state_count` states: `weights` are not longer than
/// `state_count`, not all zero, sum up to at most `2^32 - 1`, and
/// `outer_state < state_count`.
auto validate(const InitSpec& spec, uint8_t state_count) -> void;

/// Fills `field` (`size.cell_count()` cells) with the initial state `spec`.
/// Random cells depend only on `seed` and the cell index, using
/// `RngStream::InitialState`; so the same arguments give the same field on
/// any platform, and a cell's state doesn't depend on the field's other cells.
auto generate_initial_state(
    std::span<State> field,
    Size size,
    const InitSpec& spec,
    uint64_t seed) -> void;

} // namespace ca
