/** @file
 * @brief Context entropy at several scales.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "ca/cell/metrics.hpp"
#include "ca/metrics/metric.hpp"


namespace ca::metrics {

/// Coarse-grains a field by 2x2 blocks with `cell::block_majority()`.
/// The result is `width/2` x `height/2` (rounded down); an odd last column or
/// row is dropped.
auto coarse_grain(
    std::span<const State> field, Size size, std::span<State> out) -> void;

/// Fixed-point scale of `clogc()`.
inline constexpr double ClogcScale = 1 << 24;

/// `round(c * log2(c) * ClogcScale)`, 0 for c <= 1. Entropies are computed
/// from sums of these integers, which are exact and independent of the
/// summation order, so that CPU and GPU reductions give identical results.
/// The CUDA backend uses a table of these values computed on the host.
auto clogc(uint64_t c) -> int64_t;

/// The sums a context entropy is computed from (see `context_entropy()`).
struct ContextEntropySums final
{
    int64_t marginal{};     // sum of clogc() over context bins
    int64_t joint{};        // sum of clogc() over (context, state) bins

    auto operator==(const ContextEntropySums&) const -> bool = default;
};

/// The sums for `field`.
auto context_entropy_sums(
    std::span<const State> field, Size size, uint8_t state_count)
    -> ContextEntropySums;

/// Context entropy from its sums, for a field of `cell_count` cells.
auto context_entropy(
    const ContextEntropySums& sums, uint64_t cell_count, uint8_t state_count)
    -> double;

/// Entropy of a cell's state given its causal context (the W, NW, N, NE
/// neighbors, on a torus), in bits, normalized by log2(state_count):
/// 0 for a uniform field, about 1 for noise. It estimates the size of the
/// field compressed by a context-modeling compressor, per cell, but is
/// computed from a histogram, which makes it a reduction.
///
/// Context bins are given by `cell::context_bin()`. The estimate is biased
/// low when the field has few cells compared to bins.
auto context_entropy(
    std::span<const State> field, Size size, uint8_t state_count) -> double;

/// Counters of `ContextEntropy`.
struct ContextEntropyCounters final
{
    static constexpr int ScaleCount = 3;

    /// Per scale: the field size at that scale (empty: not measured), and
    /// the sums for the last frame of each time bin.
    Size sizes[ScaleCount];
    std::vector<ContextEntropySums> sums[ScaleCount];

    auto operator==(const ContextEntropyCounters&) const -> bool = default;
};

/// Columns (a scale whose field would be empty is not measured):
/// - `ctx_entropy`, `ctx_entropy_s2`, `ctx_entropy_s4`: time series;
/// - `ctx_entropy_final`, `ctx_entropy_s2_final`, `ctx_entropy_s4_final`:
///   values for the final frame.
auto finalize(const ContextEntropyCounters& c, const RunInfo& info, Record& record)
    -> void;

/// Context entropy of the field at scales 1, 2 and 4 (the field coarse-grained
/// once and twice), sampled at the last frame of each time bin.
class ContextEntropy final : public Metric
{
public:
    static constexpr int ScaleCount = ContextEntropyCounters::ScaleCount;

    auto start(const RunInfo& info, std::span<const State> frame)
        -> void override;
    auto step(uint32_t t, std::span<const State> prev, std::span<const State> cur)
        -> void override;
    auto finish(Record& record) const -> void override;

    auto counters() const noexcept -> const ContextEntropyCounters&
    { return counters_; }

private:
    RunInfo info_;
    ContextEntropyCounters counters_;
    std::vector<State> coarse_[ScaleCount - 1];
};

} // namespace ca::metrics
