/** @file
 * @brief A single run of a cellular automaton with metrics, on the CPU.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "ca/field.hpp"
#include "ca/initial_state.hpp"
#include "ca/metrics/metric.hpp"
#include "ca/sum_rule.hpp"

#include <cstdint>
#include <functional>
#include <span>
#include <vector>


namespace ca {

/// Everything that defines a run. Together with the code version, it
/// determines the run's frames and metrics exactly.
struct RunSpec final
{
    SumRule rule;
    InitSpec init;
    uint64_t seed{};
    Size size{64, 64};
    uint32_t steps{1000};
    Topology topology{Topology::Torus};
    uint32_t time_bins{16};
};

/// Called with frame number `t` (0 = initial) and the frame.
using FrameObserver = std::function<void(uint32_t t, std::span<const State>)>;

/// Generates the initial state, makes `spec.steps` steps, and feeds every
/// frame to `metrics` and to `observer` (if set). Returns the final frame.
auto run(
    const RunSpec& spec,
    std::span<const metrics::MetricPtr> metrics,
    const FrameObserver& observer = {}) -> std::vector<State>;

} // namespace ca
