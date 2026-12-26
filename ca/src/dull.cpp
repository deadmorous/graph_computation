/** @file
 * @brief Named tests that call a run dull: after the run, and as stops.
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
#include <utility>


namespace ca::dull {

namespace {

constexpr auto NaN = std::numeric_limits<double>::quiet_NaN();

constexpr auto TailFraction = 1. / 3;
constexpr auto SteadyCells = 4096.;     // field size the steadiness threshold is for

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

auto series(const Record& record, std::string_view name) -> std::span<const double>
{
    const auto& v = value(record, name);
    const auto* s = std::get_if<std::vector<double>>(&v);
    if (!s)
        fail(std::format("Dull test: column '{}' is not a time series", name));
    return *s;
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

using Defaults = std::vector<std::pair<std::string_view, double>>;

// Parameter values of a test: given ones, else defaults.
class Values final
{
public:
    Values(const Defaults& defaults, const Params& given) : values_{defaults}
    {
        for (const auto& [name, v] : given)
            for (auto& [n, d] : values_)
                if (n == name)
                    d = v;
    }

    auto operator[](std::string_view name) const -> double
    {
        for (const auto& [n, v] : values_)
            if (n == name)
                return v;
        throw std::logic_error(std::format("Dull test: no parameter '{}'", name));
    }

private:
    Defaults values_;
};

// The kinds of values a parameter takes.
enum class Kind { Count, Share, Positive };

struct Param final
{
    std::string_view name;
    double default_value;
    Kind kind;
};

auto check_value(std::string_view what, const Param& p, double v) -> void
{
    auto ok = std::isfinite(v);
    switch (p.kind)
    {
    case Kind::Count:
        ok = ok && v >= 0 && v == std::floor(v) && v < 1e9;
        break;
    case Kind::Share:
        ok = ok && v > 0 && v <= 1;
        break;
    case Kind::Positive:
        ok = ok && v > 0;
        break;
    }
    if (!ok)
        fail(std::format(
            "{}: parameter '{}' must be {}, got {}", what, p.name,
            p.kind == Kind::Count ? "a whole number >= 0"
            : p.kind == Kind::Share ? "in (0, 1]" : "positive", v));
}

auto check_params(std::string_view what, const std::vector<Param>& known, const Params& given)
    -> void
{
    for (size_t i=0; i<given.size(); ++i)
    {
        const auto& [name, v] = given[i];
        auto it = std::ranges::find(known, name, &Param::name);
        if (it == known.end())
        {
            auto names = std::string{};
            for (const auto& p : known)
                names += (names.empty() ? "" : ", ") + std::string{p.name};
            fail(std::format("{}: unknown parameter '{}' (known: {})", what, name,
                             names.empty() ? "none" : names));
        }
        for (size_t j=0; j<i; ++j)
            if (given[j].first == name)
                fail(std::format("{}: parameter '{}' given twice", what, name));
        check_value(what, *it, v);
    }
}

auto defaults_of(const std::vector<Param>& params) -> Defaults
{
    auto result = Defaults{};
    for (const auto& p : params)
        result.emplace_back(p.name, p.default_value);
    return result;
}

auto vanished(const Record& record, const metrics::RunInfo& info, const Values& p) -> bool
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
    if (static_cast<double>(period) > p["period"])
        return false;
    return (static_cast<double>(start) <= p["steps"] && dominant >= p["dominant"])
        || static_cast<double>(off) <= p["cells"];
}

// The chaotic conditions over bins [first, first + count) of the series.
auto chaotic_bins(const Record& record, const metrics::RunInfo& info, const Values& p,
                  size_t first, size_t count) -> bool
{
    if (integer(record, "cycle_start") >= 0)
        return false;
    auto part = [&](std::string_view name)
    {
        auto s = series(record, name);
        if (first + count > s.size())
            fail(std::format("Dull test: column '{}' has {} bins, not {}",
                             name, s.size(), first + count));
        return s.subspan(first, count);
    };
    auto activity = part("activity");
    auto sumsq = part("state_sumsq");
    auto corr = part("spatial_corr_d1");
    auto mi = part("temporal_mi_lag1");
    auto entropy = part("state_entropy");

    auto act = mean(activity);
    auto noise = 1 - mean(sumsq);
    if (!(noise > 0 && act / noise > p["activity"]))
        return false;
    for (auto c : corr)
        if (!(std::abs(c) < p["corr"]))
            return false;
    for (size_t i=0; i<mi.size(); ++i)
    {
        auto memory = entropy[i] > 0 ? mi[i] / entropy[i] : 1.;
        if (!(memory < p["memory"]))
            return false;
    }
    auto cells = static_cast<double>(info.size.cell_count());
    return stddev(activity) < p["steady"] * act * std::sqrt(SteadyCells / cells);
}

// The last third of the bins, at least one (as series_tail(xs, 1/3) of the
// catalog).
auto chaotic(const Record& record, const metrics::RunInfo& info, const Values& p) -> bool
{
    auto n = series(record, "activity").size();
    auto k = std::max<size_t>(
        1, static_cast<size_t>(std::ceil(static_cast<double>(n) * TailFraction)));
    k = std::min(k, n);
    return chaotic_bins(record, info, p, n - k, k);
}

struct TestDef final
{
    std::string_view name;
    std::vector<std::string_view> metrics;
    std::vector<Param> params;
    bool (*is_dull)(const Record&, const metrics::RunInfo&, const Values&);
};

const auto ChaoticMetrics = std::vector<std::string_view>{
    "global_cycle", "activity", "state_entropy", "spatial_corr", "temporal_mi"};

auto tests() -> const std::vector<TestDef>&
{
    static const auto result = std::vector<TestDef>{
        { "vanished", { "global_cycle", "state_entropy" },
          { {"steps", 20, Kind::Count}, {"dominant", 0.99, Kind::Share},
            {"period", 2, Kind::Count}, {"cells", 4, Kind::Count} },
          vanished },
        { "chaotic", ChaoticMetrics,
          { {"activity", 0.55, Kind::Positive}, {"corr", 0.2, Kind::Share},
            {"memory", 0.1, Kind::Positive}, {"steady", 0.03, Kind::Positive} },
          chaotic }
    };
    return result;
}

struct StopDef final
{
    std::string_view name;
    std::vector<Param> params;
};

auto stops() -> const std::vector<StopDef>&
{
    static const auto result = std::vector<StopDef>{
        { "vanished", {} },
        { "chaotic",
          { {"at_bin", 4, Kind::Count}, {"bins", 3, Kind::Count},
            {"activity", 0.55, Kind::Positive}, {"corr", 0.15, Kind::Share},
            {"memory", 0.05, Kind::Positive}, {"steady", 0.03, Kind::Positive} } }
    };
    return result;
}

template <typename Def>
auto find_def(const std::vector<Def>& defs, std::string_view kind, std::string_view name)
    -> const Def&
{
    for (const auto& d : defs)
        if (d.name == name)
            return d;
    auto names = std::string{};
    for (const auto& d : defs)
        names += (names.empty() ? "" : ", ") + std::string{d.name};
    fail(std::format("Unknown {} '{}' (known: {})", kind, name, names));
}

auto find(std::string_view name) -> const TestDef&
{ return find_def(tests(), "dull test", name); }

auto find_stop(std::string_view name) -> const StopDef&
{ return find_def(stops(), "dull stop", name); }

auto index_of(const std::vector<Test>& tests, std::string_view name) -> std::optional<size_t>
{
    for (size_t i=0; i<tests.size(); ++i)
        if (tests[i].name == name)
            return i;
    return std::nullopt;
}

auto metric_index(const std::vector<std::string>& metrics, std::string_view name)
    -> std::optional<size_t>
{
    auto it = std::ranges::find(metrics, name);
    if (it == metrics.end())
        return std::nullopt;
    return static_cast<size_t>(it - metrics.begin());
}

} // anonymous namespace


auto test_names() -> std::vector<std::string_view>
{
    auto result = std::vector<std::string_view>{};
    for (const auto& t : tests())
        result.push_back(t.name);
    return result;
}

auto parameters(std::string_view name) -> std::vector<std::pair<std::string_view, double>>
{ return defaults_of(find(name).params); }

auto required_metrics(std::string_view name) -> std::vector<std::string_view>
{ return find(name).metrics; }

auto validate(const Test& test) -> void
{
    const auto& def = find(test.name);
    check_params(std::format("Dull test '{}'", test.name), def.params, test.params);
}

auto is_dull(const Test& test, const Record& record, const metrics::RunInfo& info) -> bool
{
    validate(test);
    const auto& def = find(test.name);
    return def.is_dull(record, info, Values{defaults_of(def.params), test.params});
}

auto chaotic_over_bins(const Test& test, const Record& record, const metrics::RunInfo& info,
                       size_t first, size_t count) -> bool
{
    if (test.name != "chaotic")
        fail(std::format("chaotic_over_bins: test '{}' is not chaotic", test.name));
    validate(test);
    return chaotic_bins(record, info, Values{defaults_of(find("chaotic").params), test.params},
                        first, count);
}


// ---- Stops

auto stop_names() -> std::vector<std::string_view>
{
    auto result = std::vector<std::string_view>{};
    for (const auto& s : stops())
        result.push_back(s.name);
    return result;
}

auto stop_parameters(std::string_view name) -> std::vector<std::pair<std::string_view, double>>
{ return defaults_of(find_stop(name).params); }

auto validate_stops(
    const std::vector<Test>& stops, const std::vector<Test>& drop,
    const std::vector<std::string>& metrics, const metrics::RunInfo& info) -> void
{
    for (size_t i=0; i<stops.size(); ++i)
    {
        const auto& stop = stops[i];
        auto what = std::format("Dull stop '{}'", stop.name);
        const auto& def = find_stop(stop.name);
        check_params(what, def.params, stop.params);
        for (size_t j=0; j<i; ++j)
            if (stops[j].name == stop.name)
                fail(std::format("{}: given twice", what));
        auto d = index_of(drop, stop.name);
        if (!d)
            fail(std::format("{}: needs the drop test '{}'", what, stop.name));
        validate(drop[*d]);
        for (auto m : required_metrics(stop.name))
            if (!metric_index(metrics, m))
                fail(std::format("{}: needs metric '{}', which isn't measured", what, m));
        if (stop.name != "chaotic")
            continue;

        auto p = Values{defaults_of(def.params), stop.params};
        auto at_bin = p["at_bin"];
        auto bins = p["bins"];
        if (at_bin >= info.time_bins)
            fail(std::format("{}: at_bin {} is not a time bin (0 .. {})",
                             what, at_bin, info.time_bins - 1));
        if (bins < 2 || bins > at_bin + 1)
            fail(std::format("{}: bins must be in [2, at_bin + 1], got {}", what, bins));
        auto full = Values{defaults_of(find("chaotic").params), drop[*d].params};
        auto looser = [&](std::string_view name, bool lower_is_stricter)
        {
            auto s = p[name];
            auto t = full[name];
            if (lower_is_stricter ? s > t : s < t)
                fail(std::format(
                    "{}: {} {} is looser than the drop test's {} (a stop must be at "
                    "least as strict as the test it forecasts)", what, name, s, t));
        };
        looser("activity", false);
        looser("corr", true);
        looser("memory", true);
        looser("steady", true);
    }
}

Stopper::Stopper(
    const std::vector<Test>& stops, const std::vector<Test>& drop,
    const std::vector<std::string>& metrics, const metrics::RunInfo& info)
    : info_{info}
{
    validate_stops(stops, drop, metrics, info);
    for (size_t i=0; i<stops.size(); ++i)
    {
        const auto& stop = stops[i];
        auto d = *index_of(drop, stop.name);
        if (stop.name == "vanished")
            vanished_ = Vanished{
                .stop = i, .drop = d, .test = drop[d],
                .cycle_metric = *metric_index(metrics, "global_cycle")};
        else
        {
            auto p = Values{defaults_of(find_stop("chaotic").params), stop.params};
            auto chaotic = Chaotic{
                .stop = i, .drop = d,
                .at_bin = static_cast<uint32_t>(p["at_bin"]),
                .bins = static_cast<uint32_t>(p["bins"]),
                .window = Test{"chaotic", {
                    {"activity", p["activity"]}, {"corr", p["corr"]},
                    {"memory", p["memory"]}, {"steady", p["steady"]}}},
                .metrics = {}};
            for (auto m : ChaoticMetrics)
                chaotic.metrics.push_back(*metric_index(metrics, m));
            chaotic_ = std::move(chaotic);
        }
    }
}

auto Stopper::after_step(uint32_t t, std::span<const metrics::MetricPtr> metrics) -> bool
{
    if (!chaotic_ || !info_.is_sample(t) || info_.time_bin(t) != chaotic_->at_bin)
        return false;
    // The bins up to at_bin are complete: their values are final.
    auto record = Record{};
    for (auto m : chaotic_->metrics)
        metrics[m]->finish(record);
    auto first = size_t{chaotic_->at_bin + 1 - chaotic_->bins};
    if (!chaotic_bins(record, info_,
                      Values{defaults_of(find("chaotic").params), chaotic_->window.params},
                      first, chaotic_->bins))
        return false;
    stopped_ = Stopped{.stop = chaotic_->stop, .drop = chaotic_->drop, .step = t};
    return true;
}

auto Stopper::at_cycle(
    uint32_t t, std::span<const metrics::MetricPtr> metrics, std::span<const State> final)
    -> bool
{
    if (!vanished_)
        return false;
    // The cycle metric found the cycle at cycle_start + cycle_period, no later
    // than the replay: its values are final. The rest from the last frame, as
    // the state_entropy metric computes it.
    auto record = Record{};
    metrics[vanished_->cycle_metric]->finish(record);
    auto histogram = std::vector<uint64_t>(info_.state_count, 0);
    for (auto s : final)
        ++histogram[s];
    record.set("dominant_state_frac_final",
               static_cast<double>(std::ranges::max(histogram)) /
                   static_cast<double>(info_.size.cell_count()));
    if (!is_dull(vanished_->test, record, info_))
        return false;
    stopped_ = Stopped{.stop = vanished_->stop, .drop = vanished_->drop, .step = t};
    return true;
}

} // namespace ca::dull
