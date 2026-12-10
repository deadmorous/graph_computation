/** @file
 * @brief Rule families: numbered sources of sum rules for scans.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "ca/sum_rule.hpp"

#include <cstdint>
#include <optional>
#include <string_view>
#include <vector>


namespace ca_gold_pan {

/// A rule family maps a rule index (`uint64_t`) to a sum rule for a given
/// state count N and `count_self` (`vibes/000003_scanner-plan.md`, M2).
/// What a (family, N, count_self, index) means is frozen once used: tests
/// pin golden values, and a changed definition gets a new version.
///
/// Rules of families have `map9` only (torus); entries are states or
/// `ca::NoChange`, which counts as digit N.
enum class RuleFamily : uint8_t
{
    /// `sum9-enum/v1`: the index is the `map9` table read as a number in
    /// base N+1, entry 0 least significant, digit N = NoChange.
    Sum9Enum,

    /// `sum9-uniform/v1`: each entry independently uniform over the N+1
    /// values, from one fixed random sequence per (N, count_self).
    Sum9Uniform
};

/// The family's versioned name, e.g. `sum9-uniform/v1`.
auto family_name(RuleFamily family) noexcept -> std::string_view;

/// The family named `name`. Throws `std::invalid_argument` for an unknown
/// name, listing the known ones.
auto parse_family(std::string_view name) -> RuleFamily;

/// Number of rules of `sum9-enum/v1`, i.e. (N+1)^M with M the table size;
/// nothing if that is not below 2^64.
auto enum_space_size(uint8_t state_count, bool count_self) -> std::optional<uint64_t>;

/// The rule with index `index` of `sum9-enum/v1`. Throws
/// `std::invalid_argument` if the space is too large or `index` is outside it.
auto enum_rule(uint8_t state_count, bool count_self, uint64_t index) -> ca::SumRule;

/// The `sum9-enum/v1` index of `rule` (its `map9`, cut to the required
/// size). Throws `std::invalid_argument` if the space is too large or the
/// rule is invalid.
auto enum_index(const ca::SumRule& rule) -> uint64_t;

/// The rule with index `index` of `sum9-uniform/v1`, as drawn (not
/// canonicalized). Entry j of rule i is
/// `uniform_below(counter_random(K, RuleSample, i*M + j), N+1)`, with
/// `K = 0x73756d39756e6931 ^ (2N + count_self)`.
auto uniform_rule(uint8_t state_count, bool count_self, uint64_t index) -> ca::SumRule;

struct FamilyRule final
{
    uint64_t index{};
    ca::SumRule rule;

    /// Whether `rule` is the flipped twin of the family's table at `index`
    /// (only when canonicalized).
    bool flipped{};
};

/// The rules of `family` with indices `first .. last` (inclusive), in
/// index order. With `canonical`, `sum9-enum/v1` skips indices whose table
/// is not canonical, and `sum9-uniform/v1` gives the canonical form of each
/// drawn table. Throws `std::invalid_argument` on a bad range.
auto family_rules(
    RuleFamily family,
    uint8_t state_count,
    bool count_self,
    uint64_t first,
    uint64_t last,
    bool canonical) -> std::vector<FamilyRule>;

} // namespace ca_gold_pan
