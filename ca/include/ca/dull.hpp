/** @file
 * @brief Named tests that call a run dull: after the run, from its record,
 * and as stops during the run.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "ca/metrics/metric.hpp"
#include "ca/record.hpp"
#include "ca/run.hpp"

#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <utility>
#include <vector>


namespace ca::dull {

/// Parameter values by name; parameters not given have their defaults.
using Params = std::vector<std::pair<std::string, double>>;

/// A named test with parameters (see `test_names()`, `parameters()`).
struct Test final
{
    std::string name;
    Params params;

    Test() = default;
    Test(std::string name_, Params params_ = {})
        : name{std::move(name_)}, params{std::move(params_)} {}
    Test(std::string_view name_) : name{name_} {}
    Test(const char* name_) : name{name_} {}
};

/// The tests, by name. Thresholds don't depend on the state count or the
/// field size (vibes/000011_staged-scans.md, milestone 3a; definitions in
/// ca_gold_pan/doc/metrics.md, "Dull tests"); parameter defaults in
/// parentheses:
///
/// - `vanished`: the run reaches a cycle, and the final field is uniform
///   (no cell off the dominant state), or the cycle is still or blinking
///   (period <= `period` (2)) and either starts within `steps` (20) steps
///   with >= `dominant` (0.99) of the cells in one state, or ends with at
///   most `cells` (4) cells off the dominant state.
/// - `chaotic`: no cycle, and over the last third of the time bins
///   (at least one): activity / (1 - state_sumsq) > `activity` (0.55)
///   (means over the bins); |spatial_corr_d1| < `corr` (0.2) and
///   temporal_mi_lag1 / state_entropy < `memory` (0.1) in every bin; the
///   sample standard deviation of activity over the bins < `steady` (0.03)
///   * mean activity * sqrt(4096 / cells).
auto test_names() -> std::vector<std::string_view>;

/// The parameters of test `name` with their defaults. Throws
/// `std::invalid_argument` for an unknown test.
auto parameters(std::string_view name) -> std::vector<std::pair<std::string_view, double>>;

/// The metrics whose columns test `name` reads. Throws
/// `std::invalid_argument` for an unknown test.
auto required_metrics(std::string_view name) -> std::vector<std::string_view>;

/// Throws `std::invalid_argument` unless the test is known and its
/// parameters are its own, each given once, with valid values.
auto validate(const Test& test) -> void;

/// Whether `test` calls the run of `record` dull. `info` gives the field
/// size. Null (NaN) values count as failing the condition they are in, as
/// in SQL; values of a series that are null are left out of means and
/// maxima. Throws `std::invalid_argument` for an invalid test or a missing
/// column.
auto is_dull(const Test& test, const Record& record, const metrics::RunInfo& info)
    -> bool;


// ---- Stops

/// Stops end a run early as dull, forecasting a drop test of the same name,
/// which must be among the drop tests:
///
/// - `vanished`: exact. When the frames are found in a cycle (frame
///   replay), the cycle metric's values are final and so is the last frame:
///   the drop test `vanished` decides, with its parameters. No parameters of
///   its own.
/// - `chaotic`: a forecast, at the end of time bin `at_bin` (4), over the
///   bins at_bin - bins + 1 .. at_bin (`bins` 3): no cycle so far, and the
///   chaotic test's conditions over those bins with the stop's thresholds
///   `activity` (0.55), `corr` (0.15), `memory` (0.05), `steady` (0.03),
///   which must be no looser than the drop test's. Calibrated on corpus1
///   (vibe 000011, 3c-2).
auto stop_names() -> std::vector<std::string_view>;

/// The parameters of stop `name` with their defaults.
auto stop_parameters(std::string_view name)
    -> std::vector<std::pair<std::string_view, double>>;

/// Throws `std::invalid_argument` unless the stops are valid for runs with
/// `info`'s time bins, measuring `metrics`, with the drop tests `drop`:
/// known stops and parameters, each stop's test among `drop`, the metrics
/// they read measured, thresholds no looser than the drop test's.
auto validate_stops(
    const std::vector<Test>& stops, const std::vector<Test>& drop,
    const std::vector<std::string>& metrics, const metrics::RunInfo& info) -> void;

/// The stops of one run, as hooks of `ca::run()`. `metrics` names the
/// run's metrics in the order they are passed to `ca::run()`. Valid stops
/// only (`validate_stops()`).
class Stopper final : public RunStop
{
public:
    struct Stopped final
    {
        size_t stop{};          ///< index into the stops
        size_t drop{};          ///< index into the drop tests
        uint32_t step{};        ///< the last frame the run made
    };

    Stopper(const std::vector<Test>& stops, const std::vector<Test>& drop,
            const std::vector<std::string>& metrics, const metrics::RunInfo& info);

    auto after_step(uint32_t t, std::span<const metrics::MetricPtr> metrics)
        -> bool override;
    auto at_cycle(uint32_t t, std::span<const metrics::MetricPtr> metrics,
                  std::span<const State> final) -> bool override;

    /// Whether and where a stop ended the run.
    auto stopped() const noexcept -> const std::optional<Stopped>&
    { return stopped_; }

private:
    struct Chaotic final
    {
        size_t stop{};
        size_t drop{};
        uint32_t at_bin{};
        uint32_t bins{};
        Test window;            ///< the chaotic test with the stop's thresholds
        std::vector<size_t> metrics;
    };
    struct Vanished final
    {
        size_t stop{};
        size_t drop{};
        Test test;              ///< the drop test
        size_t cycle_metric{};
    };

    metrics::RunInfo info_;
    std::optional<Chaotic> chaotic_;
    std::optional<Vanished> vanished_;
    std::optional<Stopped> stopped_;
};

/// The chaotic test over bins first .. first + count - 1 of the record's
/// series instead of its tail (for the chaotic stop). Same conditions,
/// including no cycle.
auto chaotic_over_bins(const Test& test, const Record& record, const metrics::RunInfo& info,
                       size_t first, size_t count) -> bool;

} // namespace ca::dull
