/** @file
 * @brief Spatial metrics of sampled frames: correlation, Euler numbers.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/metrics/spatial.hpp"

#include <algorithm>


namespace ca::metrics {

namespace {

constexpr auto OffsetCount = CorrelationOffsets.size();

auto add_histogram(std::span<uint64_t> histogram, std::span<const State> frame)
    -> void
{
    for (auto s : frame)
        ++histogram[s];
}

/// Sum of squared state probabilities: the chance that two independent cells
/// are equal.
auto sum_p2(std::span<const uint64_t> histogram) -> double
{
    auto total = 0.;
    auto sum = 0.;
    for (auto c : histogram)
    {
        auto x = static_cast<double>(c);
        total += x;
        sum += x * x;
    }
    return total > 0 ? sum / (total * total) : 1;
}

} // anonymous namespace


// ---- SpatialCorrelation

auto finalize(const SpatialCorrelationCounters& c, const RunInfo& info, Record& record)
    -> void
{
    auto k = size_t{info.state_count};
    auto pairs = 2. * static_cast<double>(info.size.cell_count());

    auto corr = [&](size_t sample, size_t offset) -> double
    {
        auto p_random = sum_p2(std::span{c.histograms}.subspan(sample * k, k));
        if (p_random >= 1)
            return 0;
        auto p_eq = static_cast<double>(c.equal_pairs[sample * OffsetCount + offset]) / pairs;
        return (p_eq - p_random) / (1 - p_random);
    };

    auto last = size_t{info.time_bins} - 1;
    auto final_values = std::vector<double>(OffsetCount);
    for (size_t o=0; o<OffsetCount; ++o)
        final_values[o] = corr(last, o);
    record.set("spatial_corr_final", std::move(final_values));

    auto d1 = std::vector<double>(info.time_bins);
    auto d4 = std::vector<double>(info.time_bins);
    for (size_t b=0; b<info.time_bins; ++b)
    {
        d1[b] = corr(b, 0);
        d4[b] = corr(b, 2);
    }
    record.set("spatial_corr_d1", std::move(d1));
    record.set("spatial_corr_d4", std::move(d4));
}

auto SpatialCorrelation::start(const RunInfo& info, std::span<const State>) -> void
{
    info_ = info;
    counters_ = {
        .equal_pairs = std::vector<uint64_t>(size_t{info.time_bins} * OffsetCount, 0),
        .histograms = std::vector<uint64_t>(size_t{info.time_bins} * info.state_count, 0)
    };
}

auto SpatialCorrelation::step(
    uint32_t t, std::span<const State>, std::span<const State> cur) -> void
{
    if (!info_.is_sample(t))
        return;
    auto bin = size_t{info_.time_bin(t)};
    auto w = size_t{info_.size.width};
    auto h = size_t{info_.size.height};

    for (size_t o=0; o<OffsetCount; ++o)
    {
        auto dx = CorrelationOffsets[o] % w;
        auto dy = CorrelationOffsets[o] % h;
        auto equal = uint64_t{};
        for (size_t y=0; y<h; ++y)
        {
            const auto* row = cur.data() + y * w;
            const auto* below = cur.data() + ((y + dy) % h) * w;
            for (size_t x=0; x<w; ++x)
            {
                auto xr = x + dx < w ? x + dx : x + dx - w;
                equal += (row[x] == row[xr]) + (row[x] == below[x]);
            }
        }
        counters_.equal_pairs[bin * OffsetCount + o] = equal;
    }

    auto k = size_t{info_.state_count};
    add_histogram(std::span{counters_.histograms}.subspan(bin * k, k), cur);
}

auto SpatialCorrelation::finish(Record& record) const -> void
{ finalize(counters_, info_, record); }


// ---- Euler

auto finalize(const EulerCounters& c, const RunInfo& info, Record& record) -> void
{
    auto k = size_t{info.state_count};
    auto euler = [&](size_t sample, size_t s) -> int64_t
    {
        auto i = sample * k + s;
        return (static_cast<int64_t>(c.n1[i]) - static_cast<int64_t>(c.n3[i]) -
                2 * static_cast<int64_t>(c.n2[i])) / 4;
    };
    auto objects = [&](size_t sample) -> int64_t
    {
        auto hist = std::span{c.histograms}.subspan(sample * k, k);
        auto bg = static_cast<size_t>(std::ranges::max_element(hist) - hist.begin());
        auto i = sample * k + bg;
        // The complement swaps classes 1 and 3 and keeps diagonal quads.
        return (static_cast<int64_t>(c.n3[i]) - static_cast<int64_t>(c.n1[i]) -
                2 * static_cast<int64_t>(c.n2[i])) / 4;
    };

    auto last = size_t{info.time_bins} - 1;
    auto final_values = std::vector<double>(k);
    for (size_t s=0; s<k; ++s)
        final_values[s] = static_cast<double>(euler(last, s));
    record.set("euler_final", std::move(final_values));
    record.set("objects_final", objects(last));

    auto cells = static_cast<double>(info.size.cell_count());
    auto density = std::vector<double>(info.time_bins);
    for (size_t b=0; b<info.time_bins; ++b)
        density[b] = static_cast<double>(objects(b)) * 1000 / cells;
    record.set("object_density", std::move(density));
}

auto Euler::start(const RunInfo& info, std::span<const State>) -> void
{
    info_ = info;
    auto n = size_t{info.time_bins} * info.state_count;
    counters_ = {
        .n1 = std::vector<uint64_t>(n, 0),
        .n3 = std::vector<uint64_t>(n, 0),
        .n2 = std::vector<uint64_t>(n, 0),
        .histograms = std::vector<uint64_t>(n, 0)
    };
}

auto Euler::step(
    uint32_t t, std::span<const State>, std::span<const State> cur) -> void
{
    if (!info_.is_sample(t))
        return;
    auto k = size_t{info_.state_count};
    auto base = size_t{info_.time_bin(t)} * k;
    auto w = size_t{info_.size.width};
    auto h = size_t{info_.size.height};

    for (size_t y=0; y<h; ++y)
    {
        const auto* row = cur.data() + y * w;
        const auto* below = cur.data() + ((y + 1) % h) * w;
        for (size_t x=0; x<w; ++x)
        {
            auto xr = x + 1 < w ? x + 1 : 0;
            auto a = row[x], b = row[xr], c = below[x], d = below[xr];
            // Each state present in the quad, once
            State states[4] = {a, b, c, d};
            for (int i=0; i<4; ++i)
            {
                auto s = states[i];
                auto seen = false;
                for (int j=0; j<i; ++j)
                    seen |= states[j] == s;
                if (seen)
                    continue;
                switch (cell::quad_class(a, b, c, d, s))
                {
                    case 1: ++counters_.n1[base + s]; break;
                    case 2: ++counters_.n2[base + s]; break;
                    case 3: ++counters_.n3[base + s]; break;
                    default: break;
                }
            }
        }
    }
    add_histogram(std::span{counters_.histograms}.subspan(base, k), cur);
}

auto Euler::finish(Record& record) const -> void
{ finalize(counters_, info_, record); }

} // namespace ca::metrics
