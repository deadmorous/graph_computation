/** @file
 * @brief Running a scan.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca_gold_pan/scan.hpp"

#include "ca_gold_pan/parallel.hpp"

#include "ca/metrics/metric.hpp"
#include "ca/rule_code.hpp"


namespace ca_gold_pan {

auto expand_runs(const ScanConfig& config) -> std::vector<ScanRun>
{
    auto result = std::vector<ScanRun>{};
    for (const auto& rule : config.rules)
        for (const auto& init : config.inits)
        {
            auto spec = init.for_states(rule.rule.state_count);
            if (!spec)
                continue;
            for (auto size : config.sizes)
                for (auto seed : config.seeds)
                    result.push_back({
                        .spec = {
                            .rule = rule.rule,
                            .init = *spec,
                            .seed = seed,
                            .size = size,
                            .steps = config.steps,
                            .topology = ca::Topology::Torus,
                            .time_bins = config.time_bins
                        },
                        .rule_origin = rule.origin,
                        .init_name = init.name
                    });
        }
    return result;
}

auto run_id(const ScanRun& run) -> ca::Record
{
    auto result = ca::Record{};
    result.set("rule", ca::rule_code(run.spec.rule));
    result.set("rule_origin", run.rule_origin);
    result.set("init", run.init_name);
    result.set("width", int64_t{run.spec.size.width});
    result.set("height", int64_t{run.spec.size.height});
    result.set("seed", static_cast<int64_t>(run.spec.seed));
    result.set("steps", int64_t{run.spec.steps});
    return result;
}

auto evaluate(const ScanRun& run, const std::vector<std::string>& metrics)
    -> ca::Record
{
    auto ms = std::vector<ca::metrics::MetricPtr>{};
    for (const auto& name : metrics)
        ms.push_back(ca::metrics::make_metric(name));

    ca::run(run.spec, ms);

    auto record = run_id(run);
    for (const auto& m : ms)
        m->finish(record);
    return record;
}

auto run_scan(
    const std::vector<ScanRun>& runs,
    const std::vector<std::string>& metrics,
    unsigned thread_count,
    const std::function<void(const ca::Record&)>& sink,
    const std::function<void(const ScanProgress&)>& progress) -> void
{
    // Records of the current chunk, indexed by run; passed to the sink in
    // order when the chunk is done.
    auto records = std::vector<ca::Record>(runs.size());
    process_in_chunks(
        runs.size(), thread_count,
        [&](size_t i, unsigned) { records[i] = evaluate(runs[i], metrics); },
        [&](size_t begin, size_t end)
        {
            for (auto i=begin; i<end; ++i)
            {
                sink(records[i]);
                records[i] = {};
            }
            if (progress)
                progress({.done = end, .total = runs.size()});
        });
}

} // namespace ca_gold_pan
