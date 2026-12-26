/** @file
 * @brief Named tests that call a finished run dull, from its record.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/dull.hpp"

#include <algorithm>
#include <cmath>
#include <format>
#include <limits>
#include <span>
#include <stdexcept>
#include <string>


namespace ca::dull {

namespace {

constexpr auto NaN = std::numeric_limits<double>::quiet_NaN();

// vanished
constexpr auto VanishSteps = int64_t{20};
constexpr auto EmptyDominant = 0.99;
constexpr auto VanishPeriod = int64_t{2};
constexpr auto BlankCells = int64_t{4};

// chaotic
constexpr auto TailFraction = 1. / 3;
constexpr auto ChaosActivity = 0.55;     // activity / (1 - state_sumsq)
constexpr auto ChaosCorr = 0.2;          // |spatial_corr_d1|
constexpr auto ChaosMemory = 0.1;        // temporal_mi_lag1 / state_entropy
constexpr auto ChaosSteady = 0.03;       // sd(activity) / activity on 64x64
constexpr auto SteadyCells = 4096.;

[[noreturn]] auto fail(std::string_view message) -> void
{ throw std::invalid_argument(std::string{message}); }

auto value(const Record& record, std::string_view name) -> const RecordValue&
{
    const auto* v = record.find(name);
    if (!v)
        fail(std::format("Dull test: the record has no column '{}'", name));
    return *v;
}

auto integer(const Record& record, std::string_view name) -> int64_t
{
    const auto& v = value(record, name);
    if (const auto* i = std::get_if<int64_t>(&v))
        return *i;
    fail(std::format("Dull test: column '{}' is not an integer", name));
}

auto real(const Record& record, std::string_view name) -> double
{
    const auto& v = value(record, name);
    if (const auto* d = std::get_if<double>(&v))
        return *d;
    fail(std::format("Dull test: column '{}' is not a number", name));
}

// The last third of a time series, at least one bin (as series_tail(xs, 1/3)
// of the catalog).
auto tail(const Record& record, std::string_view name) -> std::span<const double>
{
    const auto& v = value(record, name);
    const auto* s = std::get_if<std::vector<double>>(&v);
    if (!s)
        fail(std::format("Dull test: column '{}' is not a time series", name));
    auto n = s->size();
    auto k = std::max<size_t>(
        1, static_cast<size_t>(std::ceil(static_cast<double>(n) * TailFraction)));
    k = std::min(k, n);
    return std::span{*s}.subspan(n - k);
}

// Mean of the non-null values; NaN if there are none.
auto mean(std::span<const double> xs) -> double
{
    auto sum = 0.;
    auto count = size_t{};
    for (auto x : xs)
        if (!std::isnan(x))
        {
            sum += x;
            ++count;
        }
    return count == 0 ? NaN : sum / static_cast<double>(count);
}

// Sample standard deviation of the non-null values; NaN for fewer than two.
auto stddev(std::span<const double> xs) -> double
{
    auto m = mean(xs);
    auto sum = 0.;
    auto count = size_t{};
    for (auto x : xs)
        if (!std::isnan(x))
        {
            sum += (x - m) * (x - m);
            ++count;
        }
    return count < 2 ? NaN : std::sqrt(sum / static_cast<double>(count - 1));
}

auto vanished(const Record& record, const metrics::RunInfo& info) -> bool
{
    auto start = integer(record, "cycle_start");
    if (start < 0)
        return false;
    auto period = integer(record, "cycle_period");
    auto dominant = real(record, "dominant_state_frac_final");
    auto cells = static_cast<double>(info.size.cell_count());
    auto off = static_cast<int64_t>(cells - std::round(dominant * cells));
    if (off == 0)
        return true;
    if (period > VanishPeriod)
        return false;
    return (start <= VanishSteps && dominant >= EmptyDominant) || off <= BlankCells;
}

auto chaotic(const Record& record, const metrics::RunInfo& info) -> bool
{
    if (integer(record, "cycle_start") >= 0)
        return false;
    auto activity = tail(record, "activity");
    auto sumsq = tail(record, "state_sumsq");
    auto corr = tail(record, "spatial_corr_d1");
    auto mi = tail(record, "temporal_mi_lag1");
    auto entropy = tail(record, "state_entropy");

    auto act = mean(activity);
    auto noise = 1 - mean(sumsq);
    if (!(noise > 0 && act / noise > ChaosActivity))
        return false;
    for (auto c : corr)
        if (!(std::abs(c) < ChaosCorr))
            return false;
    if (mi.size() != entropy.size())
        fail("Dull test: temporal_mi_lag1 and state_entropy differ in length");
    for (size_t i=0; i<mi.size(); ++i)
    {
        auto memory = entropy[i] > 0 ? mi[i] / entropy[i] : 1.;
        if (!(memory < ChaosMemory))
            return false;
    }
    auto cells = static_cast<double>(info.size.cell_count());
    return stddev(activity) < ChaosSteady * act * std::sqrt(SteadyCells / cells);
}

struct Test final
{
    std::string_view name;
    std::vector<std::string_view> metrics;
    bool (*is_dull)(const Record&, const metrics::RunInfo&);
};

auto tests() -> const std::vector<Test>&
{
    static const auto result = std::vector<Test>{
        { "vanished", { "global_cycle", "state_entropy" }, vanished },
        { "chaotic",
          { "global_cycle", "activity", "state_entropy", "spatial_corr", "temporal_mi" },
          chaotic }
    };
    return result;
}

auto find(std::string_view name) -> const Test&
{
    for (const auto& t : tests())
        if (t.name == name)
            return t;
    auto names = std::string{};
    for (const auto& t : tests())
        names += (names.empty() ? "" : ", ") + std::string{t.name};
    fail(std::format("Unknown dull test '{}' (known: {})", name, names));
}

} // anonymous namespace


auto test_names() -> std::vector<std::string_view>
{
    auto result = std::vector<std::string_view>{};
    for (const auto& t : tests())
        result.push_back(t.name);
    return result;
}

auto required_metrics(std::string_view name) -> std::vector<std::string_view>
{ return find(name).metrics; }

auto is_dull(std::string_view name, const Record& record,
             const metrics::RunInfo& info) -> bool
{ return find(name).is_dull(record, info); }

} // namespace ca::dull
