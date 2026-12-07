/** @file
 * @brief Legacy stepping of the cell2d node for rules with min_state != 0.
 *
 * Copyright (C) 2025-2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve.mail.ru>
 */

#pragma once

#include "gc_app/types/cell2d_rules.hpp"

#include "gc_types/image.hpp"


namespace gc_app::cell_aut {

/// Computes the next generation `out` of `in` (same size) for rules with
/// any `min_state`.
///
/// This is the cell2d node's original stepping code. Rules with
/// `min_state == 0` are stepped by the `ca` library instead. This code is
/// kept for `min_state != 0` because it treats cells as signed numbers
/// and tolerates states outside `[min_state, min_state + state_count)`
/// as long as neighborhood sums stay within the maps. For example, a
/// 255-state rule with `min_state == -127` on an image that also has
/// cells equal to -128. The zero-based `ca` library can't represent that.
auto advance_with_min_state(
    gc_types::I8Image& out,
    const gc_types::I8Image& in,
    const Cell2dRules& rules) -> void;

} // namespace gc_app::cell_aut
