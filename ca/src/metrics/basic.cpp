/** @file
 * @brief Basic metrics: activity, state entropy, global cycles.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/metrics/basic.hpp"

#include "ca/rng.hpp"

#include <algorithm>
#include <cmath>


namespace ca::metrics {

namespace {

auto normalized_entropy(std::span<const uint64_t> histogram) -> double
{
    if (histogram.size() < 2)
        return 0;
    auto total = uint64_t{};
    for (auto c : histogram)
        total += c;
    if (total == 0)
        return 0;
    auto h = 0.;
    for (auto c : histogram)
        if (c > 0)
        {
            auto p = static_cast<double>(c) / static_cast<double>(total);
            h -= p * std::log2(p);
        }
    return h / std::log2(static_cast<double>(histogram.size()));
}

auto add_histogram(std::span<uint64_t> histogram, std::span<const State> frame)
    -> void
{
    for (auto s : frame)
        ++histogram[s];
}

} // anonymous namespace


// ---- Activity

auto Activity::start(const RunInfo& info, std::span<const State>) -> void
{
    info_ = info;
    changed_.assign(info.time_bins, 0);
    steps_.assign(info.time_bins, 0);
    last_changed_ = 0;
}

auto Activity::step(
    uint32_t t, std::span<const State> prev, std::span<const State> cur) -> void
{
    auto changed = uint64_t{};
    for (size_t i=0; i<cur.size(); ++i)
        changed += prev[i] != cur[i];
    auto bin = info_.time_bin(t);
    changed_[bin] += changed;
    ++steps_[bin];
    last_changed_ = changed;
}

auto Activity::finish(Record& record) const -> void
{
    auto cells = static_cast<double>(info_.size.cell_count());
    auto series = std::vector<double>(info_.time_bins);
    auto total = uint64_t{};
    for (size_t i=0; i<series.size(); ++i)
    {
        series[i] = static_cast<double>(changed_[i]) / (cells * steps_[i]);
        total += changed_[i];
    }
    record.set("activity", std::move(series));
    record.set("activity_mean",
               static_cast<double>(total) / (cells * info_.step_count));
    record.set("activity_last", static_cast<double>(last_changed_) / cells);
}


// ---- StateEntropy

auto StateEntropy::start(const RunInfo& info, std::span<const State>) -> void
{
    info_ = info;
    bin_histograms_.assign(size_t{info.time_bins} * info.state_count, 0);
    last_histogram_.assign(info.state_count, 0);
}

auto StateEntropy::step(
    uint32_t t, std::span<const State>, std::span<const State> cur) -> void
{
    auto k = size_t{info_.state_count};
    auto bin = info_.time_bin(t);
    add_histogram(
        std::span{bin_histograms_}.subspan(bin * k, k), cur);
    if (t == info_.step_count)
        add_histogram(last_histogram_, cur);
}

auto StateEntropy::finish(Record& record) const -> void
{
    auto k = size_t{info_.state_count};
    auto series = std::vector<double>(info_.time_bins);
    for (size_t i=0; i<series.size(); ++i)
        series[i] = normalized_entropy(
            std::span{bin_histograms_}.subspan(i * k, k));
    record.set("state_entropy", std::move(series));
    record.set("state_entropy_final", normalized_entropy(last_histogram_));
    record.set(
        "dominant_state_frac_final",
        static_cast<double>(std::ranges::max(last_histogram_)) /
            static_cast<double>(info_.size.cell_count()));
}


// ---- GlobalCycle

auto frame_hash(std::span<const State> frame) noexcept -> uint64_t
{
    auto h = uint64_t{};
    for (size_t i=0; i<frame.size(); ++i)
        h += mix64((static_cast<uint64_t>(i) << 8 | frame[i]) +
                   0x9e3779b97f4a7c15ull);
    return h;
}

auto GlobalCycle::start(const RunInfo&, std::span<const State> frame) -> void
{
    hashes_.fill(0);
    hashes_[0] = frame_hash(frame);
    period_ = 0;
    start_ = -1;
}

auto GlobalCycle::step(
    uint32_t t, std::span<const State>, std::span<const State> cur) -> void
{
    if (period_ != 0)
        return;

    auto h = frame_hash(cur);
    auto max_period = std::min(t, MaxPeriod);
    for (uint32_t p=1; p<=max_period; ++p)
        if (hashes_[(t - p) % MaxPeriod] == h)
        {
            period_ = p;
            start_ = t - p;
            return;
        }
    hashes_[t % MaxPeriod] = h;
}

auto GlobalCycle::finish(Record& record) const -> void
{
    record.set("cycle_period", int64_t{period_});
    record.set("cycle_start", start_);
}

} // namespace ca::metrics
