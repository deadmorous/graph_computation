/** @file
 * @brief A record of named values describing a run.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/record.hpp"

#include <algorithm>
#include <cmath>
#include <format>


namespace ca {

namespace {

auto append_json_string(std::string& out, std::string_view s) -> void
{
    out += '"';
    for (auto c : s)
    {
        switch (c)
        {
            case '"':  out += "\\\""; break;
            case '\\': out += "\\\\"; break;
            case '\n': out += "\\n"; break;
            case '\r': out += "\\r"; break;
            case '\t': out += "\\t"; break;
            default:
                if (static_cast<unsigned char>(c) < 0x20)
                    out += std::format("\\u{:04x}", int{c});
                else
                    out += c;
        }
    }
    out += '"';
}

auto append_json_double(std::string& out, double v) -> void
{
    if (!std::isfinite(v))
        out += "null";
    else
        out += std::format("{}", v);  // shortest round-trip representation
}

} // anonymous namespace


auto Record::set(std::string_view name, RecordValue value) -> void
{
    auto it = std::ranges::find(columns_, name, &Column::first);
    if (it == columns_.end())
        columns_.emplace_back(std::string{name}, std::move(value));
    else
        it->second = std::move(value);
}

auto Record::find(std::string_view name) const noexcept -> const RecordValue*
{
    auto it = std::ranges::find(columns_, name, &Column::first);
    return it == columns_.end() ? nullptr : &it->second;
}

auto Record::merge(const Record& other) -> void
{
    for (const auto& [name, value] : other.columns_)
        set(name, value);
}

auto to_json(const Record& record) -> std::string
{
    auto out = std::string{"{"};
    auto first = true;
    for (const auto& [name, value] : record.columns())
    {
        if (!first)
            out += ',';
        first = false;
        append_json_string(out, name);
        out += ':';
        std::visit(
            [&]<typename T>(const T& v)
            {
                if constexpr (std::is_same_v<T, int64_t>)
                    out += std::format("{}", v);
                else if constexpr (std::is_same_v<T, double>)
                    append_json_double(out, v);
                else if constexpr (std::is_same_v<T, std::string>)
                    append_json_string(out, v);
                else
                {
                    out += '[';
                    for (size_t i=0; i<v.size(); ++i)
                    {
                        if (i > 0)
                            out += ',';
                        append_json_double(out, v[i]);
                    }
                    out += ']';
                }
            },
            value);
    }
    out += '}';
    return out;
}

} // namespace ca
