/** @file
 * @brief What a rule table tells before any run: table statistics, the map of
 * uniform fields, the mean-field series and one-step gates for seeds
 * (vibe 000013, rule pre-analysis).
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "ca/record.hpp"
#include "ca/sum_rule.hpp"

#include <cstdint>
#include <span>
#include <vector>


namespace ca::analysis {

// All functions use `map9` only (the rule on a torus) and validate the rule
// for the torus (std::invalid_argument).

/// The uniform-field map g: a field with every cell in state v becomes the
/// field with every cell in state `result[v]` (the next state at the sum of a
/// uniform neighborhood of v).
auto uniform_map(const SumRule& rule) -> std::vector<State>;

/// One step of the mean field: cells independent, with state shares p.
struct MeanFieldStep final
{
    /// The shares after the step.
    std::vector<double> shares;

    /// The probability that a cell changes its state.
    double activity{};

    /// The mutual information between a cell's state and its next state over
    /// log2 N, divided by the entropy of p over log2 N; 1 if that entropy is 0.
    double memory{};
};

/// One mean-field step from shares `p` (N values, summing to 1).
auto mean_field_step(const SumRule& rule, std::span<const double> p) -> MeanFieldStep;

/// A mean-field series from `p0`: `shares` has `steps + 1` entries (p0
/// first), `activity` and `memory` one per step (of the step from
/// `shares[t]`).
struct MeanFieldSeries final
{
    std::vector<std::vector<double>> shares;
    std::vector<double> activity;
    std::vector<double> memory;
};

auto mean_field_series(const SumRule& rule, std::span<const double> p0, uint32_t steps)
    -> MeanFieldSeries;

/// The distribution of the sum of 8 independent neighbors with state shares
/// `p`: entry s is the probability of sum s, s in [0, 8 (N - 1)].
auto neighbor_sum_distribution(std::span<const double> p) -> std::vector<double>;

/// How a mean-field series ends.
enum class SeriesKind : int64_t
{
    Fixed = 0,      ///< the last step moves p by less than the tolerance
    Cycle = 1,      ///< p returns within the tolerance after 2..16 steps
    Irregular = 2   ///< neither
};

struct FeatureOptions final
{
    /// Length of each mean-field series.
    uint32_t steps{100};

    /// Tolerance of fixed points and cycles (max norm of the shares).
    double tolerance{1e-9};

    /// Longest cycle of a series that is recognized.
    uint32_t max_period{16};

    /// Number of random starting points of the mean field.
    uint32_t random_starts{4};

    /// Share of the other states at a near-vertex starting point.
    double near_vertex{0.01};
};

/// The features of a rule as named columns (see ca_gold_pan/doc/rule-features.md):
///
/// - `rule_nochange`: the share of NoChange entries.
/// - `rule_monotone`: over pairs of entries other than NoChange with
///   different values, the share ordered like their sums minus the share
///   ordered against them (Goodman–Kruskal gamma); NaN without such pairs.
/// - `uniform_next`, `uniform_transient`, `uniform_period` (per state):
///   g(v), the steps until the orbit of v under g enters its cycle, and the
///   cycle's length; `uniform_fixed` (number of fixed states),
///   `uniform_period_lcm` (lcm of the cycle lengths).
/// - Per state v, NaN unless v is fixed (g(v) = v): `seed_birth_min`, the
///   smallest number j of defect cells (any states other than v) next to a
///   background cell that can make it leave v in one step, 0 if no j in
///   1..8 can; `seed_birth_share`, the share of reachable pairs (j, sum of
///   the defects' differences from v) at which it leaves v;
///   `defect_stays`, the share of defect states w that an isolated defect
///   keeps; `mf_growth`, the linearized growth of a sparse density of
///   defects (all other states equally likely) in one mean-field step:
///   > 1 means it grows.
/// - Per state v: `still_share`, the share of neighbor sums at which a cell
///   in state v keeps it; `still_share_mf`, the same weighted by the
///   distribution of the neighbor sum at the end of the mean-field series
///   from the centre.
/// - Per mean-field start (the N vertices, the N near-vertex points, the
///   centre, `random_starts` random points uniform on the simplex, in this
///   order): `mf_kind` (`SeriesKind`), `mf_period` (1 for a fixed point, 0
///   if irregular), and at the end (the mean over the last period of a
///   cycle, the last 16 steps if irregular) `mf_entropy` (of the shares over
///   log2 N), `mf_activity`, `mf_memory`.
///
/// Lists are `std::vector<double>`. The result depends only on the rule and
/// the options.
auto rule_features(const SumRule& rule, const FeatureOptions& options = {}) -> Record;

} // namespace ca::analysis
