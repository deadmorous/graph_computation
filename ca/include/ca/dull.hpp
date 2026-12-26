/** @file
 * @brief Named tests that call a finished run dull, from its record.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "ca/metrics/metric.hpp"
#include "ca/record.hpp"

#include <string_view>
#include <vector>


namespace ca::dull {

/// The tests, by name. Thresholds don't depend on the state count or the
/// field size (vibes/000011_staged-scans.md, milestone 3a; definitions in
/// ca_gold_pan/doc/metrics.md, "Dull tests"):
///
/// - `vanished`: the run reaches a cycle, and the final field is uniform
///   (no cell off the dominant state), or the cycle is still or blinking
///   (period <= 2) and either starts within 20 steps with >= 99 % of the cells
///   in one state, or ends with at most 4 cells off the dominant state.
/// - `chaotic`: no cycle, and over the last third of the time bins
///   (at least one): activity / (1 - state_sumsq) > 0.55 (means over the
///   bins); |spatial_corr_d1| < 0.2 and temporal_mi_lag1 / state_entropy
///   < 0.1 in every bin; the sample standard deviation of activity over the
///   bins < 0.03 * mean activity * sqrt(4096 / cells).
auto test_names() -> std::vector<std::string_view>;

/// The metrics whose columns test `name` reads. Throws
/// `std::invalid_argument` for an unknown test.
auto required_metrics(std::string_view name) -> std::vector<std::string_view>;

/// Whether test `name` calls the run of `record` dull. `info` gives the
/// field size. Null (NaN) values count as failing the condition they are in,
/// as in SQL; values of a series that are null are left out of means and
/// maxima. Throws `std::invalid_argument` for an unknown test or a missing
/// column.
auto is_dull(std::string_view name, const Record& record,
             const metrics::RunInfo& info) -> bool;

} // namespace ca::dull
