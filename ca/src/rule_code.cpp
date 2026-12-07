/** @file
 * @brief Canonical text form of sum rules on a torus.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/rule_code.hpp"

#include <charconv>
#include <format>
#include <stdexcept>


namespace ca {

namespace {

[[noreturn]] auto bad_code(std::string_view code, std::string_view why) -> void
{
    throw std::invalid_argument(
        std::format("Invalid rule code '{}': {}", code, why));
}

} // anonymous namespace


auto rule_code(const SumRule& rule) -> std::string
{
    validate(rule, Topology::Torus);

    auto result = std::format(
        "{}{}:", int{rule.state_count}, rule.count_self ? 's' : 'n');
    auto size = required_map_size(rule.state_count, rule.count_self, 9);
    auto compact = rule.state_count <= 10;
    for (size_t i=0; i<size; ++i)
    {
        if (!compact && i > 0)
            result += ',';
        auto v = rule.map9[i];
        if (v == NoChange)
            result += '-';
        else
            result += std::to_string(int{v});
    }
    return result;
}

auto parse_rule_code(std::string_view code) -> SumRule
{
    auto colon = code.find(':');
    if (colon == std::string_view::npos || colon < 2)
        bad_code(code, "expected <state_count><n|s>:<map9>");

    auto flag = code[colon - 1];
    if (flag != 'n' && flag != 's')
        bad_code(code, "expected 'n' or 's' before ':'");

    auto head = code.substr(0, colon - 1);
    auto state_count = 0;
    auto [p, ec] = std::from_chars(head.data(), head.data() + head.size(), state_count);
    if (ec != std::errc{} || p != head.data() + head.size() ||
        state_count < 1 || state_count > 255)
        bad_code(code, "state count must be an integer in [1, 255]");

    auto rule = SumRule{
        .state_count = static_cast<uint8_t>(state_count),
        .count_self = flag == 's'
    };

    auto body = code.substr(colon + 1);
    auto parse_entry = [&](std::string_view s) -> State
    {
        if (s == "-")
            return NoChange;
        auto v = 0;
        auto [p, ec] = std::from_chars(s.data(), s.data() + s.size(), v);
        if (ec != std::errc{} || p != s.data() + s.size() ||
            v < 0 || v >= state_count)
            bad_code(code, std::format("invalid entry '{}'", s));
        return static_cast<State>(v);
    };

    if (state_count <= 10)
        for (size_t i=0; i<body.size(); ++i)
            rule.map9.push_back(parse_entry(body.substr(i, 1)));
    else if (!body.empty())
        for (size_t pos=0;;)
        {
            auto comma = body.find(',', pos);
            rule.map9.push_back(parse_entry(body.substr(pos, comma - pos)));
            if (comma == std::string_view::npos)
                break;
            pos = comma + 1;
        }

    auto size = required_map_size(rule.state_count, rule.count_self, 9);
    if (rule.map9.size() != size)
        bad_code(code, std::format(
            "{} entries, expected {}", rule.map9.size(), size));

    return rule;
}

} // namespace ca
