/** @file
 * @brief Growth of the occupied region, for localized starts.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "ca/metrics/metric.hpp"


namespace ca::metrics {

/// Counters of `Growth`, per sampled frame (one per time bin).
struct GrowthCounters final
{
    State background{};                 // most common state of frame 0
    std::vector<uint64_t> occupied;     // cells not in the background state
    std::vector<uint64_t> max_dx;       // max |x - width/2| over them
    std::vector<uint64_t> max_dy;       // max |y - height/2| over them
    std::vector<uint64_t> sum_r2;       // sum of (x - width/2)² + (y - height/2)²

    auto operator==(const GrowthCounters&) const -> bool = default;
};

/// Columns, all time series except the `_final` ones:
/// - `occupied`, `occupied_final`: fraction of occupied cells;
/// - `extent`, `extent_final`: the larger of max |dx| / (width/2) and
///   max |dy| / (height/2), so 1 means the region reaches the field's edge;
/// - `gyration`: radius of gyration of the occupied cells around the
///   center, divided by min(width, height)/2; 0 if none are occupied.
auto finalize(const GrowthCounters& c, const RunInfo& info, Record& record) -> void;

/// How the occupied region grows: the cells not in the background state,
/// which is the most common state of the initial frame (for a localized start,
/// its outer state). Meant for localized starts (a pixel, a patch, a disk)
/// around the field's center; for a random fill it shows the share of
/// non-background cells.
class Growth final : public Metric
{
public:
    auto start(const RunInfo& info, std::span<const State> frame)
        -> void override;
    auto step(uint32_t t, std::span<const State> prev, std::span<const State> cur)
        -> void override;
    auto finish(Record& record) const -> void override;

    auto counters() const noexcept -> const GrowthCounters&
    { return counters_; }

private:
    RunInfo info_;
    GrowthCounters counters_;
};

} // namespace ca::metrics
