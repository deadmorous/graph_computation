/** @file
 * @brief Damage spreading: sensitivity to small perturbations.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "ca/cycle_replay.hpp"
#include "ca/metrics/metric.hpp"


namespace ca::metrics {

/// Counters of `DamageSpreading`.
struct DamageSpreadingCounters final
{
    std::vector<uint64_t> distance;     // per time bin: sum of Hamming distances
    std::vector<uint64_t> steps;        // per time bin: steps
    uint64_t initial_distance{};        // cells differing in frame 0
    uint64_t last_distance{};           // on the last step
    int64_t healed_at{-1};              // first step with distance 0, or -1

    auto operator==(const DamageSpreadingCounters&) const -> bool = default;
};

/// Distances are fractions of cells.
///
/// Columns:
/// - `damage`: time series, mean distance per time bin;
/// - `damage_initial`, `damage_final`: in frame 0 and on the last step;
/// - `damage_healed_at`: the first step where the runs coincide, or -1.
auto finalize(const DamageSpreadingCounters& c, const RunInfo& info, Record& record)
    -> void;

/// Runs a twin of the run whose initial state differs in a few cells
/// (`cell::damage_count()` perturbations by `cell::damage()`), and tracks
/// the Hamming distance between the two. If it dies out, the rule is
/// ordered; if it quickly reaches the level of unrelated fields, chaotic;
/// spreading slowly or partially is a sign of complex behavior.
///
/// Needs `RunInfo::rule`; doubles the cost of a run (less once the twin is
/// in a cycle: with `RunInfo::replay_cycles` it is replayed). A rule with
/// one state can't be perturbed: the distance stays 0.
class DamageSpreading final : public Metric
{
public:
    auto start(const RunInfo& info, std::span<const State> frame)
        -> void override;
    auto step(uint32_t t, std::span<const State> prev, std::span<const State> cur)
        -> void override;
    auto finish(Record& record) const -> void override;

    auto counters() const noexcept -> const DamageSpreadingCounters&
    { return counters_; }

private:
    RunInfo info_;
    DamageSpreadingCounters counters_;
    std::vector<State> twin_;
    std::vector<State> twin_next_;
    CycleReplay twin_replay_{0, false};
};

} // namespace ca::metrics
