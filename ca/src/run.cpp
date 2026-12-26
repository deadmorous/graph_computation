/** @file
 * @brief A single run of a cellular automaton with metrics, on the CPU.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/run.hpp"

#include "ca/cycle_replay.hpp"
#include "ca/step.hpp"

#include <format>
#include <stdexcept>


namespace ca {

namespace {

auto run_from(
    const RunSpec& spec,
    std::vector<State> cur,
    std::span<const metrics::MetricPtr> metrics,
    const FrameObserver& observer,
    RunStop* stop) -> std::vector<State>
{
    auto next = std::vector<State>(cur.size());

    auto info = metrics::RunInfo{
        .size = spec.size,
        .state_count = spec.rule.state_count,
        .step_count = spec.steps,
        .time_bins = spec.time_bins,
        .rule = &spec.rule,
        .topology = spec.topology,
        .seed = spec.seed,
        .replay_cycles = spec.replay_cycles
    };

    for (const auto& m : metrics)
        m->start(info, cur);
    if (observer)
        observer(0, cur);

    auto replay = CycleReplay{cur.size(), spec.replay_cycles};
    replay.start(cur);
    auto t = uint32_t{1};
    for (; t<=spec.steps && !replay.found(); ++t)
    {
        step(next, cur, spec.size, spec.rule, spec.topology);
        for (const auto& m : metrics)
            m->step(t, cur, next);
        if (observer)
            observer(t, next);
        cur.swap(next);
        if (stop && stop->after_step(t, metrics))
            return cur;
        if (replay.add(t, cur) && stop
            && stop->at_cycle(t, metrics, replay.frame(spec.steps)))
            return cur;
    }
    if (t > spec.steps)
        return cur;

    // In a cycle: the remaining frames are those of the cycle again.
    for (; t<=spec.steps; ++t)
    {
        auto prev = replay.frame(t - 1);
        auto frame = replay.frame(t);
        for (const auto& m : metrics)
            m->step(t, prev, frame);
        if (observer)
            observer(t, frame);
    }
    auto last = replay.frame(spec.steps);
    return {last.begin(), last.end()};
}

auto validate_run_spec(const RunSpec& spec) -> void
{
    if (spec.steps == 0)
        throw std::invalid_argument("ca::run: steps must be positive");
    if (spec.time_bins == 0 || spec.time_bins > spec.steps)
        throw std::invalid_argument(
            "ca::run: time_bins must be in [1, steps]");

    validate(spec.rule, spec.topology);
}

} // anonymous namespace


auto run(
    const RunSpec& spec,
    std::span<const metrics::MetricPtr> metrics,
    const FrameObserver& observer,
    RunStop* stop) -> std::vector<State>
{
    validate_run_spec(spec);
    validate(spec.init, spec.rule.state_count);

    auto cur = std::vector<State>(spec.size.cell_count());
    generate_initial_state(cur, spec.size, spec.init, spec.seed);
    return run_from(spec, std::move(cur), metrics, observer, stop);
}

auto run(
    const RunSpec& spec,
    std::span<const State> initial,
    std::span<const metrics::MetricPtr> metrics,
    const FrameObserver& observer,
    RunStop* stop) -> std::vector<State>
{
    validate_run_spec(spec);
    if (initial.size() != spec.size.cell_count())
        throw std::invalid_argument(std::format(
            "ca::run: the initial state has {} cells, expected {}",
            initial.size(), spec.size.cell_count()));
    for (auto state : initial)
        if (state >= spec.rule.state_count)
            throw std::invalid_argument(std::format(
                "ca::run: initial state contains state {}, "
                "but the rule has only {} states",
                state, spec.rule.state_count));

    return run_from(
        spec, std::vector<State>(initial.begin(), initial.end()),
        metrics, observer, stop);
}

} // namespace ca
