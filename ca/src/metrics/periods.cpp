/** @file
 * @brief Per-cell periods and activity at lags (period filtering).
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/metrics/periods.hpp"

#include <algorithm>


namespace ca::metrics {

auto finalize(const PeriodsCounters& c, const RunInfo& info, Record& record) -> void
{
    constexpr auto MaxLag = cell::MaxLag;
    auto cells = static_cast<double>(info.size.cell_count());

    auto hist_frac = std::vector<double>(c.period_hist.size());
    for (size_t p=0; p<hist_frac.size(); ++p)
        hist_frac[p] = static_cast<double>(c.period_hist[p]) / cells;
    record.set("period_hist_final", std::move(hist_frac));
    record.set("dominant_period", static_cast<int64_t>(
        std::ranges::max_element(c.period_hist) - c.period_hist.begin()));

    auto activity = [&](uint32_t bin, uint32_t p) -> double
    {
        auto steps = c.steps[bin * MaxLag + p - 1];
        if (steps == 0)
            return 1;   // not measured: the run is shorter than the lag
        return static_cast<double>(c.changed[bin * MaxLag + p - 1]) /
               (cells * static_cast<double>(steps));
    };

    auto last_bin = info.time_bins - 1;
    auto lag_activity = std::vector<double>(MaxLag);
    auto best_lag = 1u;
    for (uint32_t p=1; p<=MaxLag; ++p)
    {
        lag_activity[p-1] = activity(last_bin, p);
        if (lag_activity[p-1] < lag_activity[best_lag-1])
            best_lag = p;
    }
    record.set("best_lag", int64_t{best_lag});
    record.set("best_lag_activity", lag_activity[best_lag-1]);
    record.set("lag_activity", std::move(lag_activity));

    auto filtered = std::vector<double>(info.time_bins);
    for (uint32_t bin=0; bin<info.time_bins; ++bin)
        filtered[bin] = activity(bin, best_lag);
    record.set("filtered_activity", std::move(filtered));
}

auto Periods::frame(uint32_t t) -> std::span<State>
{
    auto n = info_.size.cell_count();
    return std::span{ring_}.subspan((t % MaxLag) * n, n);
}

auto Periods::start(const RunInfo& info, std::span<const State> frame0) -> void
{
    info_ = info;
    auto n = info.size.cell_count();
    ring_.assign(n * MaxLag, 0);
    repeats_.assign(n * MaxLag, 0);
    counters_ = {
        .changed = std::vector<uint64_t>(size_t{info.time_bins} * MaxLag, 0),
        .steps = std::vector<uint64_t>(size_t{info.time_bins} * MaxLag, 0),
        .period_hist = std::vector<uint64_t>(MaxLag + 1, 0)
    };
    std::ranges::copy(frame0, frame(0).begin());
}

auto Periods::step(
    uint32_t t, std::span<const State>, std::span<const State> cur) -> void
{
    auto n = cur.size();
    auto bin = info_.time_bin(t);
    auto max_lag = std::min(t, MaxLag);

    for (uint32_t p=1; p<=max_lag; ++p)
    {
        auto past = frame(t - p);
        auto changed = uint64_t{};
        auto* repeats = repeats_.data() + (p - 1) * n;
        for (size_t i=0; i<n; ++i)
        {
            auto same = cur[i] == past[i];
            repeats[i] = cell::update_repeat(repeats[i], same);
            changed += !same;
        }
        counters_.changed[bin * MaxLag + p - 1] += changed;
        ++counters_.steps[bin * MaxLag + p - 1];
    }

    // Frame t replaces frame t - MaxLag, which is no longer needed.
    std::ranges::copy(cur, frame(t).begin());

    if (t == info_.step_count)
        for (size_t i=0; i<n; ++i)
            ++counters_.period_hist[cell::cell_period(repeats_.data() + i, n)];
}

auto Periods::finish(Record& record) const -> void
{ finalize(counters_, info_, record); }

} // namespace ca::metrics
