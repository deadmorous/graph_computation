/** @file
 * @brief Temporal metrics of sampled frames: mutual information with earlier
 * frames, shift matching.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "ca/metrics/metric.hpp"

#include <array>


namespace ca::metrics {

/// Lags at which sampled frames are compared with earlier frames.
inline constexpr std::array<uint32_t, 4> TemporalLags{1, 2, 4, 8};

/// Radius of shifts in shift matching: |dx|, |dy| <= ShiftRadius.
inline constexpr int ShiftRadius = 2;
inline constexpr int ShiftCount = (2 * ShiftRadius + 1) * (2 * ShiftRadius + 1);

namespace detail {

/// The last `TemporalLags.back()` frames, for comparisons with sampled frames.
class FrameRing final
{
public:
    auto start(Size size, std::span<const State> frame0) -> void;

    /// Stores frame t; call after using the older frames at step t.
    auto push(uint32_t t, std::span<const State> frame) -> void;

    /// Frame t - lag; valid if lag <= min(t, TemporalLags.back()).
    auto past(uint32_t t, uint32_t lag) const -> std::span<const State>;

private:
    size_t cells_{};
    std::vector<State> frames_;
};

} // namespace detail


// ---- TemporalMutualInformation

/// Counters of `TemporalMutualInformation`.
struct TemporalMutualInformationCounters final
{
    /// Joint histograms of (state at t - lag, state at t) for sampled frames t.
    /// Index: ((sample * lag_count + lag index) * k + past) * k + current.
    /// All zero for a lag longer than t (not measured).
    std::vector<uint64_t> joint;

    auto operator==(const TemporalMutualInformationCounters&) const -> bool = default;
};

/// Mutual information of a cell's states at t - lag and t, in bits,
/// normalized by log2(state_count): 1 for a field that is copied exactly
/// (if all states occur equally often), 0 for independent frames (noise, or
/// a uniform field). Not measured (null) for lags longer than the sample time.
///
/// Columns:
/// - `temporal_mi_final`: at lags 1, 2, 4, 8 for the final frame;
/// - `temporal_mi_lag1`: time series at lag 1.
auto finalize(
    const TemporalMutualInformationCounters& c, const RunInfo& info, Record& record)
    -> void;

class TemporalMutualInformation final : public Metric
{
public:
    auto start(const RunInfo& info, std::span<const State> frame)
        -> void override;
    auto step(uint32_t t, std::span<const State> prev, std::span<const State> cur)
        -> void override;
    auto finish(Record& record) const -> void override;

    auto counters() const noexcept -> const TemporalMutualInformationCounters&
    { return counters_; }

private:
    RunInfo info_;
    TemporalMutualInformationCounters counters_;
    detail::FrameRing ring_;
};


// ---- ShiftMatching

/// Counters of `ShiftMatching`.
struct ShiftMatchingCounters final
{
    /// Per sampled frame: cells not in the frame's most common state.
    std::vector<uint64_t> objects;

    /// Per sampled frame t, lag and shift (dx, dy): object cells of frame t
    /// equal to the cell at (x - dx, y - dy) in frame t - lag. Index:
    /// (sample * lag_count + lag index) * ShiftCount + (dy + R) * (2R + 1) + dx + R.
    /// All zero for a lag longer than t (not measured).
    std::vector<uint64_t> matches;

    auto operator==(const ShiftMatchingCounters&) const -> bool = default;
};

/// Shift matching finds structures that move: the fraction of object cells
/// (not in the most common state) that are found in an earlier frame, shifted.
/// A high match at a non-zero shift suggests gliders; the zero-shift match
/// shows still or periodic structures.
///
/// Columns, for the best non-zero shift over lags 1, 2, 4, 8 (the smallest
/// lag, then the first shift in row order on ties):
/// - `shift_match_final`, `shift_match_final_lag`, `shift_match_final_dx`,
///   `shift_match_final_dy`: in the final frame;
/// - `shift_match_zero_final`: the zero-shift match at the same lag;
/// - `shift_match`: time series of the best non-zero shift match.
/// Fractions are 0 if there are no object cells.
auto finalize(const ShiftMatchingCounters& c, const RunInfo& info, Record& record)
    -> void;

class ShiftMatching final : public Metric
{
public:
    auto start(const RunInfo& info, std::span<const State> frame)
        -> void override;
    auto step(uint32_t t, std::span<const State> prev, std::span<const State> cur)
        -> void override;
    auto finish(Record& record) const -> void override;

    auto counters() const noexcept -> const ShiftMatchingCounters&
    { return counters_; }

private:
    RunInfo info_;
    ShiftMatchingCounters counters_;
    detail::FrameRing ring_;
};

} // namespace ca::metrics
