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
    changed_.assign(size_t{info.time_bins} * MaxLag, 0);
    steps_.assign(size_t{info.time_bins} * MaxLag, 0);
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
        // Branchless, so that the compiler can vectorize it.
        for (size_t i=0; i<n; ++i)
        {
            auto same = static_cast<uint8_t>(cur[i] == past[i]);
            auto r = repeats[i];
            repeats[i] = static_cast<uint8_t>((r + (r != 255)) * same);
            changed += 1 - same;
        }
        changed_[bin * MaxLag + p - 1] += changed;
        ++steps_[bin * MaxLag + p - 1];
    }

    // Frame t replaces frame t - MaxLag, which is no longer needed.
    std::ranges::copy(cur, frame(t).begin());
}

auto Periods::finish(Record& record) const -> void
{
    auto n = info_.size.cell_count();
    auto cells = static_cast<double>(n);

    // Periods at the end
    auto hist = std::array<uint64_t, MaxLag + 1>{};
    for (size_t i=0; i<n; ++i)
    {
        auto period = 0u;
        for (uint32_t p=1; p<=MaxLag; ++p)
            if (repeats_[(p - 1) * n + i] >= std::max(2*p, MinRepeat))
            {
                period = p;
                break;
            }
        ++hist[period];
    }
    auto hist_frac = std::vector<double>(hist.size());
    for (size_t p=0; p<hist.size(); ++p)
        hist_frac[p] = static_cast<double>(hist[p]) / cells;
    record.set("period_hist_final", std::move(hist_frac));
    record.set("dominant_period", static_cast<int64_t>(
        std::ranges::max_element(hist) - hist.begin()));

    // Activity at lags
    auto activity = [&](uint32_t bin, uint32_t p) -> double
    {
        auto steps = steps_[bin * MaxLag + p - 1];
        if (steps == 0)
            return 1;   // not measured: the run is shorter than the lag
        return static_cast<double>(changed_[bin * MaxLag + p - 1]) /
               (cells * static_cast<double>(steps));
    };

    auto last_bin = info_.time_bins - 1;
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

    auto filtered = std::vector<double>(info_.time_bins);
    for (uint32_t bin=0; bin<info_.time_bins; ++bin)
        filtered[bin] = activity(bin, best_lag);
    record.set("filtered_activity", std::move(filtered));
}

} // namespace ca::metrics
