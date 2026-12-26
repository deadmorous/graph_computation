/** @file
 * @brief Basic metrics: activity, state entropy, global cycles.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/metrics/basic.hpp"

#include <algorithm>
#include <cmath>
#include <limits>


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

auto sum_of_squared_shares(std::span<const uint64_t> histogram) -> double
{
    auto total = uint64_t{};
    for (auto c : histogram)
        total += c;
    if (total == 0)
        return std::numeric_limits<double>::quiet_NaN();
    auto sum = 0.;
    for (auto c : histogram)
    {
        auto p = static_cast<double>(c) / static_cast<double>(total);
        sum += p * p;
    }
    return sum;
}

auto add_histogram(std::span<uint64_t> histogram, std::span<const State> frame)
    -> void
{
    for (auto s : frame)
        ++histogram[s];
}

} // anonymous namespace


// ---- Activity

auto finalize(const ActivityCounters& c, const RunInfo& info, Record& record) -> void
{
    auto cells = static_cast<double>(info.size.cell_count());
    auto series = std::vector<double>(info.time_bins);
    auto total = uint64_t{};
    for (size_t i=0; i<series.size(); ++i)
    {
        series[i] = static_cast<double>(c.changed[i]) /
                    (cells * static_cast<double>(c.steps[i]));
        total += c.changed[i];
    }
    record.set("activity", std::move(series));
    record.set("activity_mean",
               static_cast<double>(total) / (cells * info.step_count));
    record.set("activity_last", static_cast<double>(c.last_changed) / cells);
}

auto Activity::start(const RunInfo& info, std::span<const State>) -> void
{
    info_ = info;
    counters_ = {
        .changed = std::vector<uint64_t>(info.time_bins, 0),
        .steps = std::vector<uint64_t>(info.time_bins, 0),
        .last_changed = 0
    };
}

auto Activity::step(
    uint32_t t, std::span<const State> prev, std::span<const State> cur) -> void
{
    auto changed = uint64_t{};
    for (size_t i=0; i<cur.size(); ++i)
        changed += prev[i] != cur[i];
    auto bin = info_.time_bin(t);
    counters_.changed[bin] += changed;
    ++counters_.steps[bin];
    counters_.last_changed = changed;
}

auto Activity::finish(Record& record) const -> void
{ finalize(counters_, info_, record); }


// ---- StateEntropy

auto finalize(const StateEntropyCounters& c, const RunInfo& info, Record& record)
    -> void
{
    auto k = size_t{info.state_count};
    auto series = std::vector<double>(info.time_bins);
    auto sumsq = std::vector<double>(info.time_bins);
    for (size_t i=0; i<series.size(); ++i)
    {
        auto histogram = std::span{c.bin_histograms}.subspan(i * k, k);
        series[i] = normalized_entropy(histogram);
        sumsq[i] = sum_of_squared_shares(histogram);
    }
    record.set("state_entropy", std::move(series));
    record.set("state_entropy_final", normalized_entropy(c.final_histogram));
    record.set(
        "dominant_state_frac_final",
        static_cast<double>(std::ranges::max(c.final_histogram)) /
            static_cast<double>(info.size.cell_count()));
    record.set("state_sumsq", std::move(sumsq));
}

auto StateEntropy::start(const RunInfo& info, std::span<const State>) -> void
{
    info_ = info;
    counters_ = {
        .bin_histograms =
            std::vector<uint64_t>(size_t{info.time_bins} * info.state_count, 0),
        .final_histogram = std::vector<uint64_t>(info.state_count, 0)
    };
}

auto StateEntropy::step(
    uint32_t t, std::span<const State>, std::span<const State> cur) -> void
{
    auto k = size_t{info_.state_count};
    auto bin = info_.time_bin(t);
    add_histogram(std::span{counters_.bin_histograms}.subspan(bin * k, k), cur);
    if (t == info_.step_count)
        add_histogram(counters_.final_histogram, cur);
}

auto StateEntropy::finish(Record& record) const -> void
{ finalize(counters_, info_, record); }


// ---- GlobalCycle

auto frame_hash(std::span<const State> frame) noexcept -> uint64_t
{
    auto h = uint64_t{};
    for (size_t i=0; i<frame.size(); ++i)
        h += cell::frame_hash_term(i, frame[i]);
    return h;
}

auto finalize(const GlobalCycleCounters& c, const RunInfo&, Record& record) -> void
{
    record.set("cycle_period", int64_t{c.period});
    record.set("cycle_start", c.start);
}

auto GlobalCycle::start(const RunInfo& info, std::span<const State> frame) -> void
{
    info_ = info;
    detector_.reset(frame_hash(frame));
}

auto GlobalCycle::step(
    uint32_t t, std::span<const State>, std::span<const State> cur) -> void
{
    if (detector_.period == 0)
        detector_.observe(t, frame_hash(cur));
}

auto GlobalCycle::finish(Record& record) const -> void
{ finalize(counters(), info_, record); }

} // namespace ca::metrics
