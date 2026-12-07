/** @file
 * @brief Basic metrics: activity, state entropy, global cycles.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "ca/metrics/metric.hpp"

#include <array>


namespace ca::metrics {

/// Fraction of cells that change per step.
///
/// Columns:
/// - `activity`: time series, mean fraction per time bin;
/// - `activity_mean`: mean over all steps;
/// - `activity_last`: fraction on the last step.
class Activity final : public Metric
{
public:
    auto start(const RunInfo& info, std::span<const State> frame)
        -> void override;
    auto step(uint32_t t, std::span<const State> prev, std::span<const State> cur)
        -> void override;
    auto finish(Record& record) const -> void override;

private:
    RunInfo info_;
    std::vector<uint64_t> changed_;     // per bin
    std::vector<uint64_t> steps_;       // per bin
    uint64_t last_changed_{};
};


/// Shannon entropy of the state histogram, normalized by log2(state_count),
/// so 0 means a uniform field and 1 equal shares of all states.
///
/// Columns:
/// - `state_entropy`: time series; the entropy of the histogram summed over
///   the frames of each time bin;
/// - `state_entropy_final`: entropy of the final frame;
/// - `dominant_state_frac_final`: the largest share of one state in the
///   final frame.
class StateEntropy final : public Metric
{
public:
    auto start(const RunInfo& info, std::span<const State> frame)
        -> void override;
    auto step(uint32_t t, std::span<const State> prev, std::span<const State> cur)
        -> void override;
    auto finish(Record& record) const -> void override;

private:
    RunInfo info_;
    std::vector<uint64_t> bin_histograms_;  // time_bins x state_count
    std::vector<uint64_t> last_histogram_;
};


/// Order-independent 64-bit hash of a frame: the sum (mod 2^64) of hashes of
/// (cell index, state). Can be computed as a parallel reduction.
auto frame_hash(std::span<const State> frame) noexcept -> uint64_t;


/// Detects the first exact repetition of the whole frame with a period of
/// at most `MaxPeriod` steps, using frame hashes.
///
/// Columns:
/// - `cycle_period`: the period, or 0 if no cycle was found (a frozen field
///   has period 1);
/// - `cycle_start`: the first frame of the cycle, or -1 if none was found.
class GlobalCycle final : public Metric
{
public:
    static constexpr uint32_t MaxPeriod = 64;

    auto start(const RunInfo& info, std::span<const State> frame)
        -> void override;
    auto step(uint32_t t, std::span<const State> prev, std::span<const State> cur)
        -> void override;
    auto finish(Record& record) const -> void override;

private:
    std::array<uint64_t, MaxPeriod> hashes_{};  // ring, frame t at t % MaxPeriod
    uint32_t period_{};
    int64_t start_{-1};
};

} // namespace ca::metrics
