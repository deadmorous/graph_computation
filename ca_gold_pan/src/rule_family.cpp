/** @file
 * @brief Rule families: numbered sources of sum rules for scans.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca_gold_pan/rule_family.hpp"

#include "ca/rng.hpp"

#include <format>
#include <stdexcept>


namespace ca_gold_pan {

namespace {

constexpr auto Sum9EnumName = std::string_view{"sum9-enum/v1"};
constexpr auto Sum9UniformName = std::string_view{"sum9-uniform/v1"};

auto check_state_count(uint8_t state_count) -> void
{
    if (state_count < 1 || state_count == ca::NoChange)
        throw std::invalid_argument(std::format(
            "Rule family: state count {} is not in [1, 254]", int{state_count}));
}

auto table_size(uint8_t state_count, bool count_self) -> size_t
{
    check_state_count(state_count);
    return ca::required_map_size(state_count, count_self, 9);
}

auto digit_value(uint64_t digit, uint8_t state_count) -> ca::State
{
    return digit == state_count ? ca::NoChange : static_cast<ca::State>(digit);
}

auto space_or_throw(uint8_t state_count, bool count_self) -> uint64_t
{
    auto size = enum_space_size(state_count, count_self);
    if (!size)
        throw std::invalid_argument(std::format(
            "{}: the space of {}{} rules has 2^64 or more rules",
            Sum9EnumName, int{state_count}, count_self ? 's' : 'n'));
    return *size;
}

} // anonymous namespace


auto family_name(RuleFamily family) noexcept -> std::string_view
{
    switch (family)
    {
    case RuleFamily::Sum9Enum: return Sum9EnumName;
    case RuleFamily::Sum9Uniform: return Sum9UniformName;
    }
    __builtin_unreachable();
}

auto parse_family(std::string_view name) -> RuleFamily
{
    if (name == Sum9EnumName)
        return RuleFamily::Sum9Enum;
    if (name == Sum9UniformName)
        return RuleFamily::Sum9Uniform;
    throw std::invalid_argument(std::format(
        "Unknown rule family '{}': expected {} or {}", name, Sum9EnumName, Sum9UniformName));
}

auto enum_space_size(uint8_t state_count, bool count_self) -> std::optional<uint64_t>
{
    auto m = table_size(state_count, count_self);
    auto base = uint64_t{state_count} + 1;
    auto result = uint64_t{1};
    for (size_t i=0; i<m; ++i)
    {
        if (result > (UINT64_MAX - 1) / base)
            return std::nullopt;
        result *= base;
    }
    return result;
}

auto enum_rule(uint8_t state_count, bool count_self, uint64_t index) -> ca::SumRule
{
    auto space = space_or_throw(state_count, count_self);
    if (index >= space)
        throw std::invalid_argument(std::format(
            "{}: index {} is outside the {} rules of {}{}",
            Sum9EnumName, index, space, int{state_count}, count_self ? 's' : 'n'));
    auto m = table_size(state_count, count_self);
    auto base = uint64_t{state_count} + 1;
    auto rule = ca::SumRule{ .state_count = state_count, .count_self = count_self };
    rule.map9.resize(m);
    for (size_t i=0; i<m; ++i)
    {
        rule.map9[i] = digit_value(index % base, state_count);
        index /= base;
    }
    return rule;
}

auto enum_index(const ca::SumRule& rule) -> uint64_t
{
    ca::validate(rule, ca::Topology::Torus);
    space_or_throw(rule.state_count, rule.count_self);
    auto m = table_size(rule.state_count, rule.count_self);
    auto base = uint64_t{rule.state_count} + 1;
    auto index = uint64_t{};
    for (size_t i=m; i-- > 0;)
    {
        auto v = rule.map9[i];
        index = index * base + (v == ca::NoChange ? rule.state_count : v);
    }
    return index;
}

auto uniform_rule(uint8_t state_count, bool count_self, uint64_t index) -> ca::SumRule
{
    auto m = table_size(state_count, count_self);
    auto key = 0x73756d39756e6931ull ^ (2 * uint64_t{state_count} + (count_self ? 1 : 0));
    auto rule = ca::SumRule{ .state_count = state_count, .count_self = count_self };
    rule.map9.resize(m);
    for (size_t j=0; j<m; ++j)
    {
        auto bits = ca::counter_random(key, ca::RngStream::RuleSample, index * m + j);
        rule.map9[j] = digit_value(ca::uniform_below(bits, state_count + 1u), state_count);
    }
    return rule;
}

auto family_rules(
        RuleFamily family,
        uint8_t state_count,
        bool count_self,
        uint64_t first,
        uint64_t last,
        bool canonical)
    -> std::vector<FamilyRule>
{
    if (last < first)
        throw std::invalid_argument(std::format(
            "{}: empty index range {}..{}", family_name(family), first, last));
    if (family == RuleFamily::Sum9Enum)
    {
        auto space = space_or_throw(state_count, count_self);
        if (last >= space)
            throw std::invalid_argument(std::format(
                "{}: index {} is outside the {} rules of {}{}",
                Sum9EnumName, last, space, int{state_count}, count_self ? 's' : 'n'));
    }

    auto result = std::vector<FamilyRule>{};
    for (auto i=first;; ++i)
    {
        if (family == RuleFamily::Sum9Enum)
        {
            auto rule = enum_rule(state_count, count_self, i);
            if (!canonical || !ca::canonical(rule).flipped)
                result.push_back({ .index = i, .rule = std::move(rule) });
        }
        else
        {
            auto rule = uniform_rule(state_count, count_self, i);
            if (canonical)
            {
                auto c = ca::canonical(rule);
                result.push_back({ .index = i, .rule = std::move(c.rule), .flipped = c.flipped });
            }
            else
                result.push_back({ .index = i, .rule = std::move(rule) });
        }
        if (i == last)
            break;
    }
    return result;
}

} // namespace ca_gold_pan
