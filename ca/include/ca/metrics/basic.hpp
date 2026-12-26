/** @file
 * @brief Basic metrics: activity, state entropy, global cycles.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "ca/cell/metrics.hpp"
#include "ca/metrics/metric.hpp"


namespace ca::metrics {

// ---- Activity

/// Counters of `Activity`.
struct ActivityCounters final
{
    std::vector<uint64_t> changed;  // per time bin: changed cells
    std::vector<uint64_t> steps;    // per time bin: steps
    uint64_t last_changed{};        // changed cells on the last step

    auto operator==(const ActivityCounters&) const -> bool = default;
};

/// Columns:
/// - `activity`: time series, mean fraction of changed cells per time bin;
/// - `activity_mean`: mean over all steps;
/// - `activity_last`: fraction on the last step.
auto finalize(const ActivityCounters& c, const RunInfo& info, Record& record) -> void;

/// Fraction of cells that change per step.
class Activity final : public Metric
{
public:
    auto start(const RunInfo& info, std::span<const State> frame)
        -> void override;
    auto step(uint32_t t, std::span<const State> prev, std::span<const State> cur)
        -> void override;
    auto finish(Record& record) const -> void override;

    auto counters() const noexcept -> const ActivityCounters&
    { return counters_; }

private:
    RunInfo info_;
    ActivityCounters counters_;
};


// ---- StateEntropy

/// Counters of `StateEntropy`.
struct StateEntropyCounters final
{
    /// Per time bin and state: cells in that state, summed over the bin's
    /// frames. Index: bin * state_count + state.
    std::vector<uint64_t> bin_histograms;

    /// Per state: cells in that state in the final frame.
    std::vector<uint64_t> final_histogram;

    auto operator==(const StateEntropyCounters&) const -> bool = default;
};

/// Entropies are Shannon entropies normalized by log2(state_count): 0 for a
/// uniform field, 1 for equal shares of all states.
///
/// Columns:
/// - `state_entropy`: time series; the entropy of the histogram summed over
///   the frames of each time bin;
/// - `state_entropy_final`: entropy of the final frame;
/// - `dominant_state_frac_final`: the largest share of one state in the
///   final frame;
/// - `state_sumsq`: time series; the sum over states of the squared shares,
///   sum_i p_i^2, of the histogram summed over the frames of each time bin
///   (the chance that two cells drawn at random share a state; 1 - sum_i p_i^2
///   is the activity of noise with these shares).
auto finalize(const StateEntropyCounters& c, const RunInfo& info, Record& record)
    -> void;

/// Entropy of the state histogram.
class StateEntropy final : public Metric
{
public:
    auto start(const RunInfo& info, std::span<const State> frame)
        -> void override;
    auto step(uint32_t t, std::span<const State> prev, std::span<const State> cur)
        -> void override;
    auto finish(Record& record) const -> void override;

    auto counters() const noexcept -> const StateEntropyCounters&
    { return counters_; }

private:
    RunInfo info_;
    StateEntropyCounters counters_;
};


// ---- GlobalCycle

/// Order-independent 64-bit hash of a frame: the sum of
/// `cell::frame_hash_term()` over the cells.
auto frame_hash(std::span<const State> frame) noexcept -> uint64_t;

/// Counters of `GlobalCycle`.
struct GlobalCycleCounters final
{
    uint32_t period{};      // 0: no cycle found
    int64_t start{-1};      // -1: no cycle found

    auto operator==(const GlobalCycleCounters&) const -> bool = default;
};

/// Columns:
/// - `cycle_period`: the period, or 0 if no cycle was found (a frozen field
///   has period 1);
/// - `cycle_start`: the first frame of the cycle, or -1 if none was found.
auto finalize(const GlobalCycleCounters& c, const RunInfo& info, Record& record)
    -> void;

/// Detects the first exact repetition of the whole frame with a period of
/// at most `cell::CycleDetector::MaxPeriod` steps, using frame hashes.
class GlobalCycle final : public Metric
{
public:
    auto start(const RunInfo& info, std::span<const State> frame)
        -> void override;
    auto step(uint32_t t, std::span<const State> prev, std::span<const State> cur)
        -> void override;
    auto finish(Record& record) const -> void override;

    auto counters() const noexcept -> GlobalCycleCounters
    { return {.period = detector_.period, .start = detector_.start}; }

private:
    RunInfo info_;
    cell::CycleDetector detector_;
};

} // namespace ca::metrics
