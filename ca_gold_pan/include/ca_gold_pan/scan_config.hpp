/** @file
 * @brief Configuration of a scan: which runs to make and what to measure.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "ca/field.hpp"
#include "ca/initial_state.hpp"
#include "ca/sum_rule.hpp"

#include <cstdint>
#include <filesystem>
#include <optional>
#include <string>
#include <string_view>
#include <vector>


namespace ca_gold_pan {

struct ScanRule final
{
    ca::SumRule rule;

    /// Where the rule came from: "inline" or the path of a `.rul` file
    /// relative to the configuration file.
    std::string origin;
};

/// An initial condition of the suite. Weights may be given as `uniform`,
/// meaning weight 1 for each state of the rule.
struct ScanInit final
{
    std::string name;
    ca::InitSpec spec;
    bool uniform_weights{false};

    /// The initial state for a rule with `state_count` states, or nothing if
    /// the initial condition doesn't apply to such rules (more weights than
    /// states, or `outer_state` not a state).
    auto for_states(uint8_t state_count) const -> std::optional<ca::InitSpec>;
};

/// A scan: every rule is run from every initial condition, with every field
/// size and every seed, for `steps` steps; every run is measured with
/// `metrics`.
struct ScanConfig final
{
    std::string name;
    std::vector<ScanRule> rules;
    std::vector<ScanInit> inits;
    std::vector<ca::Size> sizes;
    std::vector<uint64_t> seeds;
    uint32_t steps{1000};
    uint32_t time_bins{16};
    std::vector<std::string> metrics;
};

/// Parses a scan configuration from YAML text. Relative paths of rule files
/// are resolved against `base_dir`. Throws `std::runtime_error` (or
/// `std::invalid_argument`) with a description of the problem.
///
/// Format:
/// ```yaml
/// name: examples-2-state
/// rules:
///   - 2n:00-100000              # a rule code (ca/rule_code.hpp)
///   - file: rules/life.rul      # a .rul file
///   - dir: rules/2-state        # all .rul files in a directory, recursively
/// initial_conditions:
///   - name: fill-uniform
///     weights: uniform          # or a list, e.g. [3, 1]
///   - name: pixel-1
///     region: square            # whole (default), disk or square
///     radius: 0
///     outer_state: 0            # default 0
///     weights: [0, 1]
/// sizes: [64, [128, 96]]        # N means N x N
/// seeds: [1, 2, 3]              # or {count: 10}, meaning 1..10
/// steps: 1000
/// time_bins: 16                 # optional, default 16
/// metrics: [activity, state_entropy, global_cycle]   # optional, default all
/// ```
auto parse_scan_config(std::string_view yaml, const std::filesystem::path& base_dir)
    -> ScanConfig;

/// Reads and parses a scan configuration file.
auto load_scan_config(const std::filesystem::path& path) -> ScanConfig;

} // namespace ca_gold_pan
