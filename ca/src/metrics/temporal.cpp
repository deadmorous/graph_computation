/** @file
 * @brief Temporal metrics of sampled frames: mutual information with earlier
 * frames, shift matching.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/metrics/temporal.hpp"

#include <algorithm>
#include <cmath>
#include <limits>


namespace ca::metrics {

namespace {

constexpr auto LagCount = TemporalLags.size();
constexpr auto MaxLag = TemporalLags.back();
constexpr auto ShiftSide = 2 * ShiftRadius + 1;

} // anonymous namespace


// ---- FrameRing

auto detail::FrameRing::start(Size size, std::span<const State> frame0) -> void
{
    cells_ = size.cell_count();
    frames_.assign(cells_ * MaxLag, 0);
    push(0, frame0);
}

auto detail::FrameRing::push(uint32_t t, std::span<const State> frame) -> void
{
    std::ranges::copy(frame, frames_.begin() + (t % MaxLag) * cells_);
}

auto detail::FrameRing::past(uint32_t t, uint32_t lag) const
    -> std::span<const State>
{
    return std::span{frames_}.subspan(((t - lag) % MaxLag) * cells_, cells_);
}


// ---- TemporalMutualInformation

auto finalize(
    const TemporalMutualInformationCounters& c, const RunInfo& info, Record& record)
    -> void
{
    auto k = size_t{info.state_count};
    auto mi = [&](size_t sample, size_t lag) -> double
    {
        auto joint = std::span{c.joint}.subspan((sample * LagCount + lag) * k * k, k * k);
        auto total = 0.;
        auto past = std::vector<double>(k, 0);
        auto cur = std::vector<double>(k, 0);
        for (size_t a=0; a<k; ++a)
            for (size_t b=0; b<k; ++b)
            {
                auto v = static_cast<double>(joint[a * k + b]);
                total += v;
                past[a] += v;
                cur[b] += v;
            }
        if (total == 0)
            return std::numeric_limits<double>::quiet_NaN();
        if (k < 2)
            return 0;
        auto result = 0.;
        for (size_t a=0; a<k; ++a)
            for (size_t b=0; b<k; ++b)
                if (auto v = static_cast<double>(joint[a * k + b]); v > 0)
                    result += v / total * std::log2(v * total / (past[a] * cur[b]));
        return std::max(0., result / std::log2(static_cast<double>(k)));
    };

    auto last = size_t{info.time_bins} - 1;
    auto final_values = std::vector<double>(LagCount);
    for (size_t l=0; l<LagCount; ++l)
        final_values[l] = mi(last, l);
    record.set("temporal_mi_final", std::move(final_values));

    auto series = std::vector<double>(info.time_bins);
    for (size_t b=0; b<info.time_bins; ++b)
        series[b] = mi(b, 0);
    record.set("temporal_mi_lag1", std::move(series));
}

auto TemporalMutualInformation::start(const RunInfo& info, std::span<const State> frame)
    -> void
{
    info_ = info;
    auto k = size_t{info.state_count};
    counters_ = {
        .joint = std::vector<uint64_t>(size_t{info.time_bins} * LagCount * k * k, 0)
    };
    ring_.start(info.size, frame);
}

auto TemporalMutualInformation::step(
    uint32_t t, std::span<const State>, std::span<const State> cur) -> void
{
    if (info_.is_sample(t))
    {
        auto k = size_t{info_.state_count};
        auto bin = size_t{info_.time_bin(t)};
        for (size_t l=0; l<LagCount; ++l)
        {
            auto lag = TemporalLags[l];
            if (lag > t)
                break;
            auto past = ring_.past(t, lag);
            auto* joint = counters_.joint.data() + (bin * LagCount + l) * k * k;
            for (size_t i=0; i<cur.size(); ++i)
                ++joint[past[i] * k + cur[i]];
        }
    }
    ring_.push(t, cur);
}

auto TemporalMutualInformation::finish(Record& record) const -> void
{ finalize(counters_, info_, record); }


// ---- ShiftMatching

auto finalize(const ShiftMatchingCounters& c, const RunInfo& info, Record& record)
    -> void
{
    struct Best final
    {
        double match{};
        double zero{};
        uint32_t lag{};
        int dx{};
        int dy{};
    };

    auto best = [&](size_t sample) -> Best
    {
        auto result = Best{};
        auto objects = static_cast<double>(c.objects[sample]);
        if (objects == 0)
            return result;
        auto first = true;
        for (size_t l=0; l<LagCount; ++l)
        {
            const auto* m = c.matches.data() + (sample * LagCount + l) * ShiftCount;
            auto zero = static_cast<double>(m[ShiftRadius * ShiftSide + ShiftRadius]) / objects;
            for (int dy=-ShiftRadius; dy<=ShiftRadius; ++dy)
                for (int dx=-ShiftRadius; dx<=ShiftRadius; ++dx)
                {
                    if (dx == 0 && dy == 0)
                        continue;
                    auto v = static_cast<double>(
                        m[(dy + ShiftRadius) * ShiftSide + dx + ShiftRadius]) / objects;
                    if (first || v > result.match)
                    {
                        result = {v, zero, TemporalLags[l], dx, dy};
                        first = false;
                    }
                }
        }
        return result;
    };

    auto last = best(size_t{info.time_bins} - 1);
    record.set("shift_match_final", last.match);
    record.set("shift_match_final_lag", int64_t{last.lag});
    record.set("shift_match_final_dx", int64_t{last.dx});
    record.set("shift_match_final_dy", int64_t{last.dy});
    record.set("shift_match_zero_final", last.zero);

    auto series = std::vector<double>(info.time_bins);
    for (size_t b=0; b<info.time_bins; ++b)
        series[b] = best(b).match;
    record.set("shift_match", std::move(series));
}

auto ShiftMatching::start(const RunInfo& info, std::span<const State> frame) -> void
{
    info_ = info;
    counters_ = {
        .objects = std::vector<uint64_t>(info.time_bins, 0),
        .matches = std::vector<uint64_t>(size_t{info.time_bins} * LagCount * ShiftCount, 0)
    };
    ring_.start(info.size, frame);
}

auto ShiftMatching::step(
    uint32_t t, std::span<const State>, std::span<const State> cur) -> void
{
    if (info_.is_sample(t))
    {
        auto bin = size_t{info_.time_bin(t)};

        // Background: the most common state
        auto histogram = std::vector<uint64_t>(info_.state_count, 0);
        for (auto s : cur)
            ++histogram[s];
        auto bg = static_cast<State>(
            std::ranges::max_element(histogram) - histogram.begin());
        counters_.objects[bin] = cur.size() - histogram[bg];

        auto w = int64_t{info_.size.width};
        auto h = int64_t{info_.size.height};
        for (size_t l=0; l<LagCount; ++l)
        {
            auto lag = TemporalLags[l];
            if (lag > t)
                break;
            auto past = ring_.past(t, lag);
            auto* m = counters_.matches.data() + (bin * LagCount + l) * ShiftCount;
            for (int dy=-ShiftRadius; dy<=ShiftRadius; ++dy)
                for (int dx=-ShiftRadius; dx<=ShiftRadius; ++dx)
                {
                    auto matches = uint64_t{};
                    for (int64_t y=0; y<h; ++y)
                    {
                        const auto* row = cur.data() + y * w;
                        const auto* src = past.data() + ((y - dy) % h + h) % h * w;
                        for (int64_t x=0; x<w; ++x)
                        {
                            auto s = row[x];
                            auto xs = x - dx;
                            xs += (xs < 0) * w;
                            xs -= (xs >= w) * w;
                            matches += s != bg && s == src[xs];
                        }
                    }
                    m[(dy + ShiftRadius) * ShiftSide + dx + ShiftRadius] = matches;
                }
        }
    }
    ring_.push(t, cur);
}

auto ShiftMatching::finish(Record& record) const -> void
{ finalize(counters_, info_, record); }

} // namespace ca::metrics
