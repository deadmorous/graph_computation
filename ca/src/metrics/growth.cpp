/** @file
 * @brief Growth of the occupied region, for localized starts.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/metrics/growth.hpp"

#include <algorithm>
#include <cmath>
#include <cstdlib>


namespace ca::metrics {

auto finalize(const GrowthCounters& c, const RunInfo& info, Record& record) -> void
{
    auto cells = static_cast<double>(info.size.cell_count());
    auto half_w = std::max(1., info.size.width / 2.);
    auto half_h = std::max(1., info.size.height / 2.);
    auto half_min = std::min(half_w, half_h);

    auto bins = size_t{info.time_bins};
    auto occupied = std::vector<double>(bins);
    auto extent = std::vector<double>(bins);
    auto gyration = std::vector<double>(bins);
    for (size_t b=0; b<bins; ++b)
    {
        occupied[b] = static_cast<double>(c.occupied[b]) / cells;
        extent[b] = std::max(static_cast<double>(c.max_dx[b]) / half_w,
                             static_cast<double>(c.max_dy[b]) / half_h);
        gyration[b] = c.occupied[b] == 0 ? 0 :
            std::sqrt(static_cast<double>(c.sum_r2[b]) /
                      static_cast<double>(c.occupied[b])) / half_min;
    }
    record.set("occupied_final", occupied.back());
    record.set("extent_final", extent.back());
    record.set("occupied", std::move(occupied));
    record.set("extent", std::move(extent));
    record.set("gyration", std::move(gyration));
}

auto Growth::start(const RunInfo& info, std::span<const State> frame) -> void
{
    info_ = info;
    auto histogram = std::vector<uint64_t>(info.state_count, 0);
    for (auto s : frame)
        ++histogram[s];
    auto bins = size_t{info.time_bins};
    counters_ = {
        .background = static_cast<State>(
            std::ranges::max_element(histogram) - histogram.begin()),
        .occupied = std::vector<uint64_t>(bins, 0),
        .max_dx = std::vector<uint64_t>(bins, 0),
        .max_dy = std::vector<uint64_t>(bins, 0),
        .sum_r2 = std::vector<uint64_t>(bins, 0)
    };
}

auto Growth::step(uint32_t t, std::span<const State>, std::span<const State> cur)
    -> void
{
    if (!info_.is_sample(t))
        return;
    auto bin = info_.time_bin(t);
    auto w = int64_t{info_.size.width};
    auto h = int64_t{info_.size.height};
    auto occupied = uint64_t{};
    auto max_dx = int64_t{};
    auto max_dy = int64_t{};
    auto sum_r2 = uint64_t{};
    for (int64_t y=0; y<h; ++y)
        for (int64_t x=0; x<w; ++x)
        {
            if (cur[y * w + x] == counters_.background)
                continue;
            auto dx = x - w / 2;
            auto dy = y - h / 2;
            ++occupied;
            max_dx = std::max(max_dx, std::abs(dx));
            max_dy = std::max(max_dy, std::abs(dy));
            sum_r2 += static_cast<uint64_t>(dx * dx + dy * dy);
        }
    counters_.occupied[bin] = occupied;
    counters_.max_dx[bin] = static_cast<uint64_t>(max_dx);
    counters_.max_dy[bin] = static_cast<uint64_t>(max_dy);
    counters_.sum_r2[bin] = sum_r2;
}

auto Growth::finish(Record& record) const -> void
{ finalize(counters_, info_, record); }

} // namespace ca::metrics
