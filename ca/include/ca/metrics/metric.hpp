/** @file
 * @brief Interface of streaming metrics of a run.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "ca/field.hpp"
#include "ca/record.hpp"
#include "ca/sum_rule.hpp"

#include <cstdint>
#include <memory>
#include <span>
#include <string_view>
#include <vector>


namespace ca::metrics {

/// What a metric knows about the run it observes.
struct RunInfo final
{
    Size size;
    uint8_t state_count{};

    /// Number of steps; frames are numbered 0 (initial) to `step_count`.
    uint32_t step_count{};

    /// Steps 1..step_count are split into this many bins of (nearly) equal
    /// length; time series in records have one value per bin.
    uint32_t time_bins{16};

    /// The run's rule, topology and seed, for metrics that make runs of
    /// their own (e.g. damage spreading). May be null for other metrics.
    const SumRule* rule{};
    Topology topology{Topology::Torus};
    uint64_t seed{};

    /// Whether runs a metric makes of its own may replay cycles (as
    /// `RunSpec::replay_cycles`).
    bool replay_cycles{true};

    /// The bin of step `t`, 1 <= t <= step_count.
    auto time_bin(uint32_t t) const noexcept -> uint32_t
    { return static_cast<uint32_t>(uint64_t{t - 1} * time_bins / step_count); }

    /// Whether step `t` is the last step of its time bin. Sampled metrics
    /// measure these frames only, one per time bin.
    auto is_sample(uint32_t t) const noexcept -> bool
    { return t == step_count || time_bin(t + 1) != time_bin(t); }
};

/// A streaming metric: sees every frame once, in order, and keeps only
/// a bounded amount of state (counters, histograms, a few recent frames).
///
/// Metrics follow the "case A" rules of `vibes/000001_interesting-ca-rules.md`:
/// they accumulate integer counters during the run and compute floating-point
/// values only in `finish()`, so that a GPU implementation can produce
/// identical records.
class Metric
{
public:
    virtual ~Metric() = default;

    /// Called once with frame 0, before any step.
    virtual auto start(const RunInfo& info, std::span<const State> frame)
        -> void = 0;

    /// Called after step `t` (1-based) with the previous and the new frame.
    virtual auto step(
        uint32_t t,
        std::span<const State> prev,
        std::span<const State> cur) -> void = 0;

    /// Writes the metric's columns into `record`.
    virtual auto finish(Record& record) const -> void = 0;
};

using MetricPtr = std::unique_ptr<Metric>;

/// Names of all metrics `make_metric()` knows.
auto metric_names() -> std::vector<std::string_view>;

/// Creates the metric with the given name.
/// Throws `std::invalid_argument` for an unknown name.
auto make_metric(std::string_view name) -> MetricPtr;

} // namespace ca::metrics
