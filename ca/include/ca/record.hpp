/** @file
 * @brief A record of named values describing a run.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include <cstdint>
#include <string>
#include <string_view>
#include <utility>
#include <variant>
#include <vector>


namespace ca {

using RecordValue =
    std::variant<int64_t, double, std::string, std::vector<double>>;

/// Named values (columns) in insertion order. Records from different
/// versions of the code may have different columns; a missing column means
/// "not measured", never zero.
class Record final
{
public:
    using Column = std::pair<std::string, RecordValue>;

    /// Sets column `name`, replacing its value if it exists.
    auto set(std::string_view name, RecordValue value) -> void;

    /// The value of column `name`, or nullptr.
    auto find(std::string_view name) const noexcept -> const RecordValue*;

    auto columns() const noexcept -> const std::vector<Column>&
    { return columns_; }

    /// Appends the columns of `other`, replacing existing ones.
    auto merge(const Record& other) -> void;

private:
    std::vector<Column> columns_;
};

/// The record as a one-line JSON object. Doubles are written with enough
/// digits to round-trip; non-finite doubles are written as null.
auto to_json(const Record& record) -> std::string;

} // namespace ca
