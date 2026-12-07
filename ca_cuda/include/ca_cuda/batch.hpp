/** @file
 * @brief Running batches of runs on the GPU (spike).
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "ca/metrics/basic.hpp"
#include "ca/run.hpp"

#include <span>
#include <string>
#include <vector>


namespace ca::cuda {

/// Whether a CUDA device is available.
auto device_available() -> bool;

/// Name of the CUDA device in use.
auto device_name() -> std::string;

struct BatchOptions final
{
    /// Download the final frame of every run.
    bool final_frames{false};
};

struct BatchResult final
{
    /// Activity counters of each run, identical to those of the CPU
    /// `ca::metrics::Activity`.
    std::vector<metrics::ActivityCounters> activity;

    /// Final frames, if requested.
    std::vector<std::vector<State>> final_frames;
};

/// Makes the runs on the GPU: initial state, all steps and the activity
/// counters stay on the device, one thread block per run; only the counters
/// (and optionally the final frames) are downloaded.
///
/// Spike limitations: torus only; activity is the only metric; a run's field
/// (two frames plus the rule map) must fit into a block's shared memory,
/// about 220x220 cells on compute capability 8.9.
///
/// Throws `std::invalid_argument` on invalid or unsupported runs and
/// `std::runtime_error` on CUDA errors.
auto run_batch(std::span<const RunSpec> runs, const BatchOptions& options = {})
    -> BatchResult;

} // namespace ca::cuda
