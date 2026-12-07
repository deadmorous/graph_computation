/** @file
 * @brief Plain data passed between the host code and the batch kernel.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "ca/field.hpp"

#include <cuda_runtime_api.h>

#include <cstdint>


namespace ca::cuda::detail {

/// One run, packed for the device. Offsets point into the batch arrays.
struct DeviceRun final
{
    uint64_t seed;
    uint32_t width;
    uint32_t height;
    uint32_t steps;
    uint32_t time_bins;
    uint32_t map_offset;        // into maps
    uint32_t map_size;
    uint32_t weights_offset;    // into weights
    uint32_t weight_count;
    uint32_t weight_total;
    uint32_t radius;
    uint32_t counters_offset;   // into counters: changed[bins], steps[bins], last
    uint64_t frame_offset;      // into frames (if frames are downloaded)
    uint8_t state_count;
    uint8_t count_self;
    uint8_t region;
    State outer_state;
};

struct KernelArgs final
{
    const DeviceRun* runs;
    uint32_t run_count;
    const State* maps;
    const uint32_t* weights;
    unsigned long long* counters;
    State* frames;              // nullptr: don't download final frames
    uint32_t max_cells;
    uint32_t max_map_size;
};

/// Shared memory needed per block.
auto shared_memory_bytes(const KernelArgs& args) -> size_t;

/// Launches one block per run. Returns the launch error, if any.
auto launch_batch_kernel(const KernelArgs& args) -> cudaError_t;

} // namespace ca::cuda::detail
