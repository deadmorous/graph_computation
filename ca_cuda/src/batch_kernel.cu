/** @file
 * @brief Batch kernel: whole runs on the device, one block per run.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "batch_kernel.hpp"

#include "ca/cell/init.hpp"
#include "ca/cell/step.hpp"
#include "ca/sum_rule.hpp"


namespace ca::cuda::detail {

namespace {

constexpr unsigned BlockSize = 256;

/// Computes `next` from `cur` for the cells of this thread; returns the
/// number of changed cells.
template <bool CountSelf>
__device__ auto step_cells(
    State* next, const State* cur, const State* map, uint32_t w, uint32_t h)
    -> unsigned
{
    auto changed = 0u;
    auto n = w * h;
    for (auto i = threadIdx.x; i < n; i += blockDim.x)
    {
        auto y = i / w;
        auto x = i - y * w;
        auto xl = x == 0 ? w - 1 : x - 1;
        auto xr = x + 1 == w ? 0 : x + 1;
        const auto* c = cur + y * w;
        const auto* p = cur + (y == 0 ? h - 1 : y - 1) * w;
        const auto* nx = cur + (y + 1 == h ? 0 : y + 1) * w;
        auto sum = cell::neighborhood_sum<CountSelf>(p, c, nx, xl, x, xr);
        auto s = next_state(map, c[x], sum);
        next[i] = s;
        changed += s != c[x];
    }
    return changed;
}

__global__ void batch_kernel(KernelArgs args)
{
    extern __shared__ unsigned char smem[];
    __shared__ unsigned block_changed;

    const auto& run = args.runs[blockIdx.x];
    auto w = run.width;
    auto h = run.height;
    auto n = w * h;

    auto* cur = reinterpret_cast<State*>(smem);
    auto* next = cur + args.max_cells;
    auto* map = next + args.max_cells;

    // Rule map into shared memory
    for (auto i = threadIdx.x; i < run.map_size; i += blockDim.x)
        map[i] = args.maps[run.map_offset + i];

    // Initial state
    auto params = cell::InitParams{
        .region = static_cast<InitRegion>(run.region),
        .radius = run.radius,
        .outer_state = run.outer_state,
        .weights = args.weights + run.weights_offset,
        .weight_count = run.weight_count,
        .weight_total = run.weight_total
    };
    auto size = Size{w, h};
    for (auto i = threadIdx.x; i < n; i += blockDim.x)
    {
        auto y = i / w;
        cur[i] = cell::initial_state(params, run.seed, size, i - y * w, y);
    }
    if (threadIdx.x == 0)
        block_changed = 0;
    __syncthreads();

    // Activity counters, kept by thread 0 and flushed at the end of each bin
    auto* counters = args.counters + run.counters_offset;
    auto bin_changed = 0ull;
    auto bin_steps = 0ull;
    auto last_changed = 0ull;

    for (uint32_t t = 1; t <= run.steps; ++t)
    {
        auto changed = run.count_self
            ? step_cells<true>(next, cur, map, w, h)
            : step_cells<false>(next, cur, map, w, h);

        changed = __reduce_add_sync(0xffffffffu, changed);
        if ((threadIdx.x & 31) == 0)
            atomicAdd(&block_changed, changed);
        __syncthreads();

        if (threadIdx.x == 0)
        {
            last_changed = block_changed;
            block_changed = 0;
            bin_changed += last_changed;
            ++bin_steps;
            auto bin = static_cast<uint32_t>(
                uint64_t{t - 1} * run.time_bins / run.steps);
            auto next_bin = static_cast<uint32_t>(
                uint64_t{t} * run.time_bins / run.steps);
            if (t == run.steps || next_bin != bin)
            {
                counters[bin] = bin_changed;
                counters[run.time_bins + bin] = bin_steps;
                bin_changed = 0;
                bin_steps = 0;
            }
        }

        auto* tmp = cur;
        cur = next;
        next = tmp;
        __syncthreads();
    }

    if (threadIdx.x == 0)
        counters[2 * run.time_bins] = last_changed;

    if (args.frames)
        for (auto i = threadIdx.x; i < n; i += blockDim.x)
            args.frames[run.frame_offset + i] = cur[i];
}

} // anonymous namespace


auto shared_memory_bytes(const KernelArgs& args) -> size_t
{
    return 2 * size_t{args.max_cells} + args.max_map_size;
}

auto launch_batch_kernel(const KernelArgs& args) -> cudaError_t
{
    auto bytes = shared_memory_bytes(args);
    auto error = cudaFuncSetAttribute(
        batch_kernel, cudaFuncAttributeMaxDynamicSharedMemorySize,
        static_cast<int>(bytes));
    if (error != cudaSuccess)
        return error;
    batch_kernel<<<args.run_count, BlockSize, bytes>>>(args);
    return cudaGetLastError();
}

} // namespace ca::cuda::detail
