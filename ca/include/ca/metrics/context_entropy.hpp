/** @file
 * @brief Context entropy at several scales.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "ca/metrics/metric.hpp"


namespace ca::metrics {

/// Coarse-grains a field by 2x2 blocks: the block's state is the most common
/// state among its cells; on ties, the tied state that comes first in the
/// order top-left, top-right, bottom-left, bottom-right. The tie-break
/// depends on positions only, so relabeling states commutes with it.
/// The result is `width/2` x `height/2` (rounded down); an odd last column or
/// row is dropped.
auto coarse_grain(
    std::span<const State> field, Size size, std::span<State> out) -> void;

/// Entropy of a cell's state given its causal context (the W, NW, N, NE
/// neighbors, on a torus), in bits, normalized by log2(state_count):
/// 0 for a uniform field, about 1 for noise. It estimates the size of the
/// field compressed by a context-modeling compressor, per cell, but is
/// computed from a histogram, which makes it a reduction.
///
/// With `state_count^5 <= 2^17` (up to 10 states), each (context, state) pair
/// has its own bin; above that, contexts are hashed into fewer bins. The
/// estimate is biased low when the field has few cells compared to bins.
auto context_entropy(
    std::span<const State> field, Size size, uint8_t state_count) -> double;

/// Context entropy of the field at scales 1, 2 and 4 (the field coarse-grained
/// once and twice), sampled at the last frame of each time bin.
///
/// Columns (a scale whose field would be empty is not measured):
/// - `ctx_entropy`, `ctx_entropy_s2`, `ctx_entropy_s4`: time series;
/// - `ctx_entropy_final`, `ctx_entropy_s2_final`, `ctx_entropy_s4_final`:
///   values for the final frame.
class ContextEntropy final : public Metric
{
public:
    static constexpr int ScaleCount = 3;

    auto start(const RunInfo& info, std::span<const State> frame)
        -> void override;
    auto step(uint32_t t, std::span<const State> prev, std::span<const State> cur)
        -> void override;
    auto finish(Record& record) const -> void override;

private:
    RunInfo info_;
    std::vector<double> values_[ScaleCount];    // per time bin
    std::vector<State> coarse_[ScaleCount - 1];
};

} // namespace ca::metrics
