/** @file
 * @brief The `clamp_states` node: cell states clamped to a state count.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "gc/computation_node_fwd.hpp"
#include "gc/computation_context_fwd.hpp"
#include "mpk/mix/value/value_fwd.hpp"

namespace gc_app::cell_aut {

auto make_clamp_states(mpk::mix::value::ConstValueSpan, const gc::ComputationContext&)
    -> std::shared_ptr<gc::ComputationNode>;

} // namespace gc_app::cell_aut
