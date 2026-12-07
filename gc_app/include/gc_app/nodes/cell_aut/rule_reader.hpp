/** @file
 * @brief TODO: Brief docstring.
 *
 * TODO: More documentation here
 *
 * Copyright (C) 2025 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve.mail.ru>
 */

#pragma once

#include "gc_app/types/cell2d_rules.hpp"

#include "gc/computation_node_fwd.hpp"
#include "gc/computation_context_fwd.hpp"
#include "mpk/mix/value/value_fwd.hpp"

#include <string>

namespace gc_app::cell_aut {

/// Reads rules from a `.rul` file (see `examples/cell_aut/rules`).
/// `count_self` is not stored in the file and is always false.
/// Throws on I/O and format errors.
auto read_rules(const std::string& path) -> Cell2dRules;

auto make_rule_reader(mpk::mix::value::ConstValueSpan, const gc::ComputationContext&)
    -> std::shared_ptr<gc::ComputationNode>;

} // namespace gc_app::cell_aut
