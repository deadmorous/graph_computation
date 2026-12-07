/** @file
 * @brief Canonical text form of sum rules on a torus.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "ca/sum_rule.hpp"

#include <string>
#include <string_view>


namespace ca {

/// The rule code: `<state_count><n|s>:<map9>`, where `n` means the cell itself
/// is not counted and `s` means it is (`count_self`). `map9` lists the entries
/// for sums `0 .. required_map_size()-1`; entries past that can't be reached
/// and are not part of the code. Each entry is a state or `-` for `NoChange`.
/// With up to 10 states, entries are single digits; with more, they are
/// separated by commas.
///
/// Examples: Life is `2n:00-100000`; a 3-state rule `3s:0-21--0120012-00120`.
///
/// Only `map9` is encoded, so the code describes the rule on a torus.
/// Throws `std::invalid_argument` if `rule` is not valid on a torus.
auto rule_code(const SumRule& rule) -> std::string;

/// Parses a rule code. The result has `map9` of exactly
/// `required_map_size()` entries and empty `map6`, `map4`.
/// Throws `std::invalid_argument` on a malformed code.
auto parse_rule_code(std::string_view code) -> SumRule;

} // namespace ca
