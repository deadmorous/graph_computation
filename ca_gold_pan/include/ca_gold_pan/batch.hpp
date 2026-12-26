/** @file
 * @brief Batch runs: many runs sharing state count, size and protocol, with
 * results as columns.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "ca/dull.hpp"
#include "ca/field.hpp"

#include <cstddef>
#include <cstdint>
#include <functional>
#include <span>
#include <stdexcept>
#include <stop_token>
#include <string>
#include <string_view>
#include <variant>
#include <vector>


namespace ca_gold_pan {

/// What all runs of a batch share. Runs of a batch have records of the same
/// shape, so their results fit into columns.
struct BatchSpec final
{
    uint8_t state_count{2};
    bool count_self{false};
    ca::Size size{64, 64};
    uint32_t steps{1000};
    uint32_t time_bins{16};

    /// Metric names (see `ca::metrics::metric_names()`).
    std::vector<std::string> metrics;

    /// Texts of initial-state recipes (see `Recipe`); runs refer to them by
    /// index.
    std::vector<std::string> recipes;

    /// Drop tests (see `ca::dull::test_names()`), evaluated in order on each
    /// finished record; the metrics they read must be measured. If any, the
    /// column `DullTestColumn` follows the metric columns.
    std::vector<ca::dull::Test> drop_tests;

    /// Dull stops (see `ca::dull::stop_names()`): each ends a run early as
    /// dull by the drop test of its name, which must be among `drop_tests`.
    /// If any, the column `DullStepColumn` comes last; the row of a stopped
    /// run has no metric values (NaN or 0).
    std::vector<ca::dull::Test> dull_stops;

    /// Judge first: if there are drop tests and they read fewer metrics than
    /// `metrics`, each run is first stepped with the metrics they read only;
    /// a run they call dull ends there, and the others are stepped again from
    /// the initial state with the remaining metrics. The records of runs that
    /// aren't dull are the same either way; in the row of a dull run, the
    /// columns of metrics no drop test reads are unspecified (NaN or 0).
    bool lookahead{false};
};

/// The column, present if there are drop tests, with the index into
/// `BatchSpec::drop_tests` of the first test that called the run dull, or -1
/// (int64).
inline constexpr auto DullTestColumn = std::string_view{"dull_test"};

/// The column, present if there are dull stops, with the last step of a run
/// a stop ended, or -1 (int64).
inline constexpr auto DullStepColumn = std::string_view{"dull_step"};

/// The runs of a batch, B of them.
struct BatchRuns final
{
    /// Rule tables, B rows of M entries, M = `ca::required_map_size(
    /// state_count, count_self, 9)`: entry `s` is the next state for
    /// neighborhood sum `s`, or `ca::NoChange`.
    std::span<const ca::State> rules;

    /// Index into `BatchSpec::recipes`, per run.
    std::span<const uint32_t> recipe_index;

    /// Seed, per run.
    std::span<const uint64_t> seeds;
};

/// Values of one column for all runs of a batch: `length == 0` means one
/// value per run (B values), otherwise `length` values per run (B ×
/// `length`, row by row).
struct Column final
{
    using Data = std::variant<
        std::vector<int64_t>,
        std::vector<uint64_t>,
        std::vector<double>>;

    std::string name;
    size_t length{};
    Data data;
};

struct BatchProgress final
{
    size_t done{};
    size_t total{};
};

struct BatchOptions final
{
    /// Number of threads; 0 means all hardware threads.
    unsigned thread_count{};

    /// Called from the calling thread between chunks of runs. May throw to
    /// stop the batch; the exception is passed through.
    std::function<void(const BatchProgress&)> progress;

    std::stop_token stop;
};

/// Thrown by `run_batch()` when a stop was requested.
struct BatchCancelled final : std::runtime_error
{
    BatchCancelled() : std::runtime_error{"The batch was cancelled"} {}
};

/// Makes the runs and returns their results as columns: first `init_hash`
/// (`ca::metrics::frame_hash()` of the initial field, uint64), then the
/// metric columns in the order of the records of `ca::run()`, then
/// `DullTestColumn` if there are drop tests, then `DullStepColumn` if there
/// are dull stops.
///
/// Validates everything before running (rule entries, recipe indices, sizes
/// of the spans; each recipe is evaluated twice from scratch for its first
/// run, and must give the same field) and throws `std::invalid_argument`
/// with a description. Results don't depend on `thread_count` or on how
/// runs are split into batches.
auto run_batch(
    const BatchSpec& spec,
    const BatchRuns& runs,
    const BatchOptions& options = {}) -> std::vector<Column>;

} // namespace ca_gold_pan
