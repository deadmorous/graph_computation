/** @file
 * @brief Per-cell periods and activity at lags (period filtering).
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "ca/cell/metrics.hpp"
#include "ca/metrics/metric.hpp"


namespace ca::metrics {

/// Counters of `Periods`.
struct PeriodsCounters final
{
    /// Per time bin and lag 1..MaxLag: cells that differ from their state
    /// that many steps earlier, and steps counted (steps with t >= lag).
    /// Index: bin * MaxLag + lag - 1.
    std::vector<uint64_t> changed;
    std::vector<uint64_t> steps;

    /// Cells with period 0 (aperiodic), 1, ..., MaxLag at the end of the run.
    std::vector<uint64_t> period_hist;

    auto operator==(const PeriodsCounters&) const -> bool = default;
};

/// Columns:
/// - `period_hist_final`: fractions of cells with period 0 (aperiodic),
///   1, ..., MaxLag at the end of the run;
/// - `dominant_period`: the most common period at the end (0..MaxLag);
/// - `lag_activity`: activity at lags 1..MaxLag over the last time bin;
/// - `best_lag`, `best_lag_activity`: the best lag and its activity there;
/// - `filtered_activity`: time series of the activity at the best lag.
auto finalize(const PeriodsCounters& c, const RunInfo& info, Record& record) -> void;

/// Short per-cell periods, and how the field looks every n-th frame.
///
/// Keeps the last `MaxLag` frames. On every step it counts, for each lag
/// p = 1..MaxLag, the cells whose state differs from their state p steps
/// earlier (activity at lag p), and per cell, for how many consecutive steps
/// the state has equaled the one p steps earlier.
///
/// A cell's period at the end of the run is given by `cell::cell_period()`:
/// the smallest lag p for which that run of equalities is at least
/// `max(2p, MinRepeat)` steps long, i.e. the cell has repeated its last p
/// states at least twice; 0 (aperiodic) if there is no such lag.
///
/// The best lag is the lag with the lowest activity over the last time bin,
/// the smallest one on ties; watching every best-lag-th frame shows the field
/// as still as possible.
class Periods final : public Metric
{
public:
    static constexpr uint32_t MaxLag = cell::MaxLag;

    auto start(const RunInfo& info, std::span<const State> frame)
        -> void override;
    auto step(uint32_t t, std::span<const State> prev, std::span<const State> cur)
        -> void override;
    auto finish(Record& record) const -> void override;

    auto counters() const noexcept -> const PeriodsCounters&
    { return counters_; }

private:
    RunInfo info_;
    PeriodsCounters counters_;

    /// Frames t-1 .. t-MaxLag; frame t-p is at (t-p) % MaxLag.
    std::vector<State> ring_;

    /// Per cell and lag: consecutive steps with equal state at that lag,
    /// saturating at 255. Index: (lag-1) * cell_count + cell.
    std::vector<uint8_t> repeats_;

    auto frame(uint32_t t) -> std::span<State>;
};

} // namespace ca::metrics
