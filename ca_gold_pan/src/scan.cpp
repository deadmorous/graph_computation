/** @file
 * @brief Running a scan.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca_gold_pan/scan.hpp"

#include "ca/metrics/metric.hpp"
#include "ca/rule_code.hpp"

#include <algorithm>
#include <atomic>
#include <exception>
#include <mutex>
#include <thread>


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
    if (thread_count == 0)
        thread_count = std::max(1u, std::thread::hardware_concurrency());

    // Runs are processed in chunks: all threads work on a chunk, then its
    // records go to the sink in order. This keeps memory bounded and the
    // output order deterministic.
    auto chunk_size = std::max<size_t>(256, size_t{thread_count} * 16);

    for (size_t begin=0; begin<runs.size(); begin+=chunk_size)
    {
        auto end = std::min(begin + chunk_size, runs.size());
        auto records = std::vector<ca::Record>(end - begin);
        auto next = std::atomic<size_t>{begin};
        auto error = std::exception_ptr{};
        auto error_mutex = std::mutex{};

        auto work = [&]
        {
            for (;;)
            {
                auto i = next.fetch_add(1);
                if (i >= end)
                    return;
                try {
                    records[i - begin] = evaluate(runs[i], metrics);
                }
                catch (...) {
                    auto lock = std::scoped_lock{error_mutex};
                    if (!error)
                        error = std::current_exception();
                    next = end;
                }
            }
        };

        {
            auto threads = std::vector<std::jthread>{};
            auto n = std::min<size_t>(thread_count, end - begin);
            for (size_t t=1; t<n; ++t)
                threads.emplace_back(work);
            work();
        }

        if (error)
            std::rethrow_exception(error);

        for (const auto& record : records)
            sink(record);

        if (progress)
            progress({.done = end, .total = runs.size()});
    }
}

} // namespace ca_gold_pan
