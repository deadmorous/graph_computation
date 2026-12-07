/** @file
 * @brief Running a scan.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "ca_gold_pan/scan_config.hpp"

#include "ca/record.hpp"
#include "ca/run.hpp"

#include <cstddef>
#include <functional>
#include <string>
#include <vector>


namespace ca_gold_pan {

/// A run of a scan, with the columns that identify it (the run id).
struct ScanRun final
{
    ca::RunSpec spec;
    std::string rule_origin;
    std::string init_name;
};

/// All runs of a scan, in a fixed order: rules, then initial conditions,
/// then sizes, then seeds. Initial conditions that don't apply to a rule's
/// state count are skipped.
auto expand_runs(const ScanConfig& config) -> std::vector<ScanRun>;

/// The columns identifying a run: rule (code), rule_origin, init, width,
/// height, seed, steps. Enough to replay the run.
auto run_id(const ScanRun& run) -> ca::Record;

/// Makes the run and returns its record: the run id, then all metrics.
auto evaluate(const ScanRun& run, const std::vector<std::string>& metrics)
    -> ca::Record;

struct ScanProgress final
{
    size_t done{};
    size_t total{};
};

/// Evaluates `runs` on `thread_count` threads (0 means all hardware
/// threads) and passes the records to `sink` in the order of `runs`.
/// `progress`, if set, is called from the calling thread from time to time.
auto run_scan(
    const std::vector<ScanRun>& runs,
    const std::vector<std::string>& metrics,
    unsigned thread_count,
    const std::function<void(const ca::Record&)>& sink,
    const std::function<void(const ScanProgress&)>& progress = {}) -> void;

} // namespace ca_gold_pan
