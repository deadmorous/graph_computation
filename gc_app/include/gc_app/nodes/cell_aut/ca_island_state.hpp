/** @file
 * @brief The `ca_island_state` node: an island on a uniform background as the initial
 * state of a cellular automaton (`ca::init_islands`).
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

auto make_ca_island_state(mpk::mix::value::ConstValueSpan, const gc::ComputationContext&)
    -> std::shared_ptr<gc::ComputationNode>;

} // namespace gc_app::cell_aut
