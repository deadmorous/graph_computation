/** @file
 * @brief A single run of a cellular automaton with metrics, on the CPU.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/run.hpp"

#include "ca/step.hpp"

#include <stdexcept>


namespace ca {

auto run(
    const RunSpec& spec,
    std::span<const metrics::MetricPtr> metrics,
    const FrameObserver& observer) -> std::vector<State>
{
    if (spec.steps == 0)
        throw std::invalid_argument("ca::run: steps must be positive");
    if (spec.time_bins == 0 || spec.time_bins > spec.steps)
        throw std::invalid_argument(
            "ca::run: time_bins must be in [1, steps]");

    validate(spec.rule, spec.topology);
    validate(spec.init, spec.rule.state_count);

    auto cur = std::vector<State>(spec.size.cell_count());
    auto next = std::vector<State>(cur.size());
    generate_initial_state(cur, spec.size, spec.init, spec.seed);

    auto info = metrics::RunInfo{
        .size = spec.size,
        .state_count = spec.rule.state_count,
        .step_count = spec.steps,
        .time_bins = spec.time_bins,
        .rule = &spec.rule,
        .topology = spec.topology,
        .seed = spec.seed
    };

    for (const auto& m : metrics)
        m->start(info, cur);
    if (observer)
        observer(0, cur);

    for (uint32_t t=1; t<=spec.steps; ++t)
    {
        step(next, cur, spec.size, spec.rule, spec.topology);
        for (const auto& m : metrics)
            m->step(t, cur, next);
        if (observer)
            observer(t, next);
        cur.swap(next);
    }

    return cur;
}

} // namespace ca
