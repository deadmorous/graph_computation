/** @file
 * @brief One time step of a sum-based cellular automaton on the CPU.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "ca/field.hpp"
#include "ca/sum_rule.hpp"

#include <span>


namespace ca {

/// Computes the next generation `out` of field `in`.
///
/// - `in` and `out` must both have `size.cell_count()` cells and must not
///   overlap.
/// - `rule` is validated for `topology` (see `validate()`).
/// - On a torus, the neighbors of a cell are taken modulo the field size, so
///   on a field 1 or 2 cells wide (or high) some neighbors are the same cell,
///   counted several times.
/// - A rectangular field narrower or lower than 2 cells is copied unchanged.
///
/// Throws `std::invalid_argument` on wrong sizes or an invalid rule, and
/// `std::out_of_range` if `in` contains states outside the rule's range
/// such that a neighborhood sum falls outside the map.
auto step(
    std::span<State> out,
    std::span<const State> in,
    Size size,
    const SumRule& rule,
    Topology topology) -> void;

} // namespace ca
