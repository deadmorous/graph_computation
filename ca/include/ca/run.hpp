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

    /// Once the frames are in a cycle, replay them instead of stepping
    /// (`CycleReplay`). Doesn't change frames or records: only the time.
    bool replay_cycles{true};
};

/// Called with frame number `t` (0 = initial) and the frame.
using FrameObserver = std::function<void(uint32_t t, std::span<const State>)>;

/// Decides whether to end a run early (dull stops, `ca::dull::Stopper`).
/// When a hook returns true, `run()` returns at once: the metrics have seen
/// the frames up to that point only.
class RunStop
{
public:
    virtual ~RunStop() = default;

    /// After stepped frame `t` was fed to `metrics` (not called for
    /// frames replayed from a cycle).
    virtual auto after_step(uint32_t t, std::span<const metrics::MetricPtr> metrics)
        -> bool = 0;

    /// When the frames are found to be in a cycle, after frame `t` (with
    /// `spec.replay_cycles` only); `final` is the run's last frame.
    virtual auto at_cycle(
        uint32_t t, std::span<const metrics::MetricPtr> metrics,
        std::span<const State> final) -> bool = 0;
};

/// Generates the initial state, makes `spec.steps` steps, and feeds every
/// frame to `metrics` and to `observer` (if set). Returns the final frame.
/// With `spec.replay_cycles`, frames after a detected cycle are replayed,
/// not stepped (the same frames). With `stop`, returns the frame at which
/// a hook of `stop` ended the run.
auto run(
    const RunSpec& spec,
    std::span<const metrics::MetricPtr> metrics,
    const FrameObserver& observer = {},
    RunStop* stop = nullptr) -> std::vector<State>;

/// Like `run()` above, but starts from `initial` instead of the state
/// `spec.init` describes (`spec.init` is ignored). `initial` must have
/// `spec.size.cell_count()` cells with states below `spec.rule.state_count`;
/// throws `std::invalid_argument` otherwise.
auto run(
    const RunSpec& spec,
    std::span<const State> initial,
    std::span<const metrics::MetricPtr> metrics,
    const FrameObserver& observer = {},
    RunStop* stop = nullptr) -> std::vector<State>;

} // namespace ca
