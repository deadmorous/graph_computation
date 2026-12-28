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
    /// log2 N, divided by the entropy of p over log2 N, at most 1; 1 if that
    /// entropy is below 1e-12 (near a vertex both are roundoff).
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

    /// Share of the other states at a far-from-vertex starting point.
    double far_vertex{0.1};

    /// Size of the seeded offset of the centre start (so that an exactly
    /// symmetric unstable fixed point is not reported as an end).
    double centre_jitter{1e-6};

    /// Most tiles tested per rule (see `tiles` below); 0 skips the tilings
    /// (no tiles, NaN shares).
    uint32_t tile_budget{32768};

    /// Whether to test the stability of fixed ends (`mf_stable`, NaN if
    /// not). Tilings and stability are most of the cost; the rest takes
    /// about 0.1 ms per rule.
    bool stability{true};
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
/// - `frame_monotone`: `rule_monotone` of the rule seen in the frame of
///   the background, i.e. -`rule_monotone` when g is the reversal
///   v -> N - 1 - v (two states: 0 and 1 swap), else `rule_monotone`;
///   `frame_flip`: the share of entries that flip the state in that frame
///   (the NoChange share when g is the reversal, else 0).
/// - Per state v, NaN unless v is on a cycle of g (fixed or not; the
///   background cell should go to g(v)): `seed_birth_min`, the smallest
///   number j of defect cells (any states other than v) next to a
///   background cell that can make it miss g(v) in one step, 0 if no j in
///   1..8 can; `seed_birth_share`, the share of reachable pairs (j, sum of
///   the defects' differences from v) at which it misses g(v);
///   `defect_stays`, the share of defect states w at which an isolated
///   defect is still a defect after the step (any state but g(v)); `mf_growth`, the linearized growth of a sparse density of
///   defects (all other states equally likely) in one mean-field step:
///   > 1 means it grows.
/// - Per state v: `still_share`, the share of neighbor sums at which a cell
///   in state v keeps it; `still_share_mf`, the same weighted by the
///   distribution of the neighbor sum at the end of the mean-field series
///   from the centre.
/// - Per mean-field start (the N vertices, the N near-vertex points, the N
///   far-from-vertex points, the jittered centre, `random_starts` random
///   points uniform on the simplex, in this order): `mf_kind`
///   (`SeriesKind`), `mf_period` (1 for a fixed point, 0 if irregular), and
///   at the end (the mean over the last period of a cycle, the last 16 steps
///   if irregular) `mf_entropy` (of the shares over log2 N), `mf_activity`,
///   `mf_memory`, `mf_activity_norm` (activity over 1 - the sum of squared
///   shares, both means over the window, as in the `chaotic` dull test; NaN
///   at a vertex); `mf_stable` for a fixed end (NaN otherwise, or without
///   `stability`): 1 if N small perturbations towards seeded random points
///   all shrink to at most half within `steps`, -1 if one grows at least
///   twofold, 0 otherwise.
/// - Over the non-vertex starts: `mf_memory_max`, `mf_activity_min`,
///   `mf_activity_norm_min` (NaN entries ignored). Low memory and high
///   activity at every such start: the mean field is noise from anywhere
///   but the vertices.
///   `mf_vertex_ends`: how many of them end on a vertex (one share above
///   1 - 1e-6 at the last step; a cycle of uniform fields counts): those end
///   with memory 1, so `mf_memory_max` is 1 when this is positive.
/// - Tilings: patterns periodic with an a x b tile (a <= b <= 3, shapes
///   1x2, 1x3, 2x2, 2x3, 3x3 in this order), not uniform and of no smaller
///   shape, one per class under translation, reflection and rotation. A
///   shape is enumerated completely while its N^(ab) tiles fit what is left
///   of `tile_budget`; otherwise it and the larger shapes share the rest as
///   seeded random tiles over 2 or 3 distinct states. `tiles` (classes
///   tested), `tiles_exhaustive` (1 if every shape was complete),
///   `tiles_still` (one step leaves the pattern as it is), `tiles_periodic`
///   (not still, and after 1..4 steps the pattern is itself translated),
///   `tiles_still_share`, `tiles_periodic_share` (of `tiles`), and
///   `tile_still_example`, the first still tile as text (rows separated by
///   `/`, states by `,` above 10 states), empty if none.
///
/// Lists are `std::vector<double>`. The result depends only on the rule and
/// the options.
auto rule_features(const SumRule& rule, const FeatureOptions& options = {}) -> Record;

} // namespace ca::analysis
