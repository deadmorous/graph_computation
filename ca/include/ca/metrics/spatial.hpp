/** @file
 * @brief Spatial metrics of sampled frames: correlation, Euler numbers.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "ca/cell/metrics.hpp"
#include "ca/metrics/metric.hpp"

#include <array>


namespace ca::metrics {

// ---- SpatialCorrelation

/// Offsets at which `SpatialCorrelation` compares cells.
inline constexpr std::array<uint32_t, 5> CorrelationOffsets{1, 2, 4, 8, 16};

/// Counters of `SpatialCorrelation`, per sampled frame (one per time bin).
struct SpatialCorrelationCounters final
{
    /// Index: sample * offset_count + offset index. Pairs of cells at the
    /// offset horizontally and vertically (2 * cells pairs) with equal states.
    std::vector<uint64_t> equal_pairs;

    /// Index: sample * state_count + state.
    std::vector<uint64_t> histograms;

    auto operator==(const SpatialCorrelationCounters&) const -> bool = default;
};

/// The correlation at an offset is the fraction of equal pairs, rescaled so
/// that 0 is what independent cells with the frame's state histogram give and
/// 1 means all pairs are equal: (P_eq - sum p²) / (1 - sum p²); 0 for a
/// uniform frame.
///
/// Columns:
/// - `spatial_corr_final`: correlation at offsets 1, 2, 4, 8, 16 in the
///   final frame;
/// - `spatial_corr_d1`, `spatial_corr_d4`: time series at offsets 1 and 4.
auto finalize(const SpatialCorrelationCounters& c, const RunInfo& info, Record& record)
    -> void;

/// Correlation of cell states at several distances, in sampled frames.
class SpatialCorrelation final : public Metric
{
public:
    auto start(const RunInfo& info, std::span<const State> frame)
        -> void override;
    auto step(uint32_t t, std::span<const State> prev, std::span<const State> cur)
        -> void override;
    auto finish(Record& record) const -> void override;

    auto counters() const noexcept -> const SpatialCorrelationCounters&
    { return counters_; }

private:
    RunInfo info_;
    SpatialCorrelationCounters counters_;
};


// ---- Euler

/// Counters of `Euler`, per sampled frame (one per time bin).
struct EulerCounters final
{
    /// Quads of classes 1, 3 and 2 (`cell::quad_class()`) per state.
    /// Index: sample * state_count + state.
    std::vector<uint64_t> n1;
    std::vector<uint64_t> n3;
    std::vector<uint64_t> n2;

    /// Index: sample * state_count + state.
    std::vector<uint64_t> histograms;

    auto operator==(const EulerCounters&) const -> bool = default;
};

/// Euler numbers with 8-connectivity: connected regions minus holes.
/// The objects of a frame are the cells not in its most common state
/// (the background); their Euler number is computed from the background's
/// quad counts, as that of the complement.
///
/// Columns:
/// - `euler_final`: Euler number of each state's cells in the final frame;
/// - `objects_final`: Euler number of the objects in the final frame;
/// - `object_density`: time series, Euler number of the objects per 1000
///   cells.
auto finalize(const EulerCounters& c, const RunInfo& info, Record& record) -> void;

/// Euler numbers of sampled frames: a cheap stand-in for counting objects.
class Euler final : public Metric
{
public:
    auto start(const RunInfo& info, std::span<const State> frame)
        -> void override;
    auto step(uint32_t t, std::span<const State> prev, std::span<const State> cur)
        -> void override;
    auto finish(Record& record) const -> void override;

    auto counters() const noexcept -> const EulerCounters&
    { return counters_; }

private:
    RunInfo info_;
    EulerCounters counters_;
};

} // namespace ca::metrics
