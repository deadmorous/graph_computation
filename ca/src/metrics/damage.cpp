/** @file
 * @brief Damage spreading: sensitivity to small perturbations.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/metrics/damage.hpp"

#include "ca/cell/metrics.hpp"
#include "ca/step.hpp"

#include <stdexcept>


namespace ca::metrics {

namespace {

auto hamming(std::span<const State> a, std::span<const State> b) -> uint64_t
{
    auto result = uint64_t{};
    for (size_t i=0; i<a.size(); ++i)
        result += a[i] != b[i];
    return result;
}

} // anonymous namespace


auto finalize(const DamageSpreadingCounters& c, const RunInfo& info, Record& record)
    -> void
{
    auto cells = static_cast<double>(info.size.cell_count());
    auto series = std::vector<double>(info.time_bins);
    for (size_t i=0; i<series.size(); ++i)
        series[i] = static_cast<double>(c.distance[i]) /
                    (cells * static_cast<double>(c.steps[i]));
    record.set("damage", std::move(series));
    record.set("damage_initial", static_cast<double>(c.initial_distance) / cells);
    record.set("damage_final", static_cast<double>(c.last_distance) / cells);
    record.set("damage_healed_at", c.healed_at);
}

auto DamageSpreading::start(const RunInfo& info, std::span<const State> frame) -> void
{
    if (!info.rule)
        throw std::invalid_argument("DamageSpreading: RunInfo has no rule");

    info_ = info;
    counters_ = {
        .distance = std::vector<uint64_t>(info.time_bins, 0),
        .steps = std::vector<uint64_t>(info.time_bins, 0)
    };

    twin_.assign(frame.begin(), frame.end());
    twin_next_.resize(frame.size());
    auto k = uint32_t{info.state_count};
    if (k > 1)
    {
        auto n = cell::damage_count(frame.size());
        for (uint32_t j=0; j<n; ++j)
        {
            auto d = cell::damage(info.seed, j, frame.size(), k);
            twin_[d.index] = static_cast<State>((twin_[d.index] + d.offset) % k);
        }
    }
    twin_replay_ = CycleReplay{frame.size(), info.replay_cycles};
    twin_replay_.start(twin_);
    counters_.initial_distance = hamming(frame, twin_);
    if (counters_.initial_distance == 0)
        counters_.healed_at = 0;
}

auto DamageSpreading::step(
    uint32_t t, std::span<const State>, std::span<const State> cur) -> void
{
    if (!twin_replay_.found())
    {
        ca::step(twin_next_, twin_, info_.size, *info_.rule, info_.topology);
        twin_.swap(twin_next_);
        twin_replay_.add(t, twin_);
    }
    // in a cycle, the twin's frame is replayed (twin_ keeps the frame that closed it)
    auto twin = twin_replay_.found() ? twin_replay_.frame(t) : std::span<const State>{twin_};

    auto distance = hamming(cur, twin);
    auto bin = info_.time_bin(t);
    counters_.distance[bin] += distance;
    ++counters_.steps[bin];
    counters_.last_distance = distance;
    if (distance == 0 && counters_.healed_at < 0)
        counters_.healed_at = t;
}

auto DamageSpreading::finish(Record& record) const -> void
{ finalize(counters_, info_, record); }

} // namespace ca::metrics
