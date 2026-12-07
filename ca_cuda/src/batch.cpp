/** @file
 * @brief Running batches of runs on the GPU (spike).
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca_cuda/batch.hpp"

#include "batch_kernel.hpp"

#include <cuda_runtime_api.h>

#include <algorithm>
#include <format>
#include <stdexcept>


namespace ca::cuda {

namespace {

using detail::DeviceRun;
using detail::KernelArgs;

auto check(cudaError_t error, std::string_view what) -> void
{
    if (error != cudaSuccess)
        throw std::runtime_error(std::format(
            "CUDA: {}: {}", what, cudaGetErrorString(error)));
}

/// Device memory holding a copy of a host vector.
template <typename T>
class DeviceBuffer final
{
public:
    explicit DeviceBuffer(size_t size)
        : size_{size}
    {
        if (size_ > 0)
            check(cudaMalloc(reinterpret_cast<void**>(&data_), size_ * sizeof(T)),
                  "cudaMalloc");
    }

    explicit DeviceBuffer(const std::vector<T>& host)
        : DeviceBuffer(host.size())
    {
        if (size_ > 0)
            check(cudaMemcpy(data_, host.data(), size_ * sizeof(T),
                             cudaMemcpyHostToDevice),
                  "cudaMemcpy to device");
    }

    DeviceBuffer(const DeviceBuffer&) = delete;
    auto operator=(const DeviceBuffer&) -> DeviceBuffer& = delete;

    ~DeviceBuffer()
    { cudaFree(data_); }

    auto data() const noexcept -> T*
    { return data_; }

    auto download() const -> std::vector<T>
    {
        auto result = std::vector<T>(size_);
        if (size_ > 0)
            check(cudaMemcpy(result.data(), data_, size_ * sizeof(T),
                             cudaMemcpyDeviceToHost),
                  "cudaMemcpy to host");
        return result;
    }

private:
    T* data_{};
    size_t size_{};
};

} // anonymous namespace


auto device_available() -> bool
{
    auto count = 0;
    return cudaGetDeviceCount(&count) == cudaSuccess && count > 0;
}

auto device_name() -> std::string
{
    auto props = cudaDeviceProp{};
    check(cudaGetDeviceProperties(&props, 0), "cudaGetDeviceProperties");
    return props.name;
}

auto run_batch(std::span<const RunSpec> runs, const BatchOptions& options)
    -> BatchResult
{
    if (runs.empty())
        return {};

    // Pack the runs
    auto device_runs = std::vector<DeviceRun>{};
    auto maps = std::vector<State>{};
    auto weights = std::vector<uint32_t>{};
    auto counters_size = size_t{};
    auto frames_size = uint64_t{};
    auto max_cells = uint32_t{};
    auto max_map_size = uint32_t{};

    for (const auto& spec : runs)
    {
        if (spec.topology != Topology::Torus)
            throw std::invalid_argument("ca::cuda::run_batch: torus only");
        if (spec.steps == 0 || spec.time_bins == 0 || spec.time_bins > spec.steps)
            throw std::invalid_argument(
                "ca::cuda::run_batch: invalid steps or time_bins");
        validate(spec.rule, Topology::Torus);
        validate(spec.init, spec.rule.state_count);

        auto cells = spec.size.cell_count();
        if (cells == 0 || cells > 0xffffffffu)
            throw std::invalid_argument("ca::cuda::run_batch: invalid field size");

        auto map_size = static_cast<uint32_t>(
            required_map_size(spec.rule.state_count, spec.rule.count_self, 9));
        auto params = init_params(spec.init);

        device_runs.push_back({
            .seed = spec.seed,
            .width = spec.size.width,
            .height = spec.size.height,
            .steps = spec.steps,
            .time_bins = spec.time_bins,
            .map_offset = static_cast<uint32_t>(maps.size()),
            .map_size = map_size,
            .weights_offset = static_cast<uint32_t>(weights.size()),
            .weight_count = params.weight_count,
            .weight_total = params.weight_total,
            .radius = params.radius,
            .counters_offset = static_cast<uint32_t>(counters_size),
            .frame_offset = frames_size,
            .state_count = spec.rule.state_count,
            .count_self = spec.rule.count_self,
            .region = static_cast<uint8_t>(params.region),
            .outer_state = params.outer_state
        });

        maps.insert(maps.end(), spec.rule.map9.begin(),
                    spec.rule.map9.begin() + map_size);
        weights.insert(weights.end(), spec.init.weights.begin(),
                       spec.init.weights.end());
        counters_size += 2 * size_t{spec.time_bins} + 1;
        frames_size += cells;
        max_cells = std::max(max_cells, static_cast<uint32_t>(cells));
        max_map_size = std::max(max_map_size, map_size);
    }
    if (counters_size > 0xffffffffu)
        throw std::invalid_argument("ca::cuda::run_batch: batch too large");

    // Check shared memory
    auto args = KernelArgs{
        .run_count = static_cast<uint32_t>(device_runs.size()),
        .max_cells = max_cells,
        .max_map_size = max_map_size
    };
    auto device = 0;
    check(cudaGetDevice(&device), "cudaGetDevice");
    auto shared_limit = 0;
    check(cudaDeviceGetAttribute(
              &shared_limit, cudaDevAttrMaxSharedMemoryPerBlockOptin, device),
          "cudaDeviceGetAttribute");
    // Leave room for static shared memory of the kernel
    if (detail::shared_memory_bytes(args) + 64 > static_cast<size_t>(shared_limit))
        throw std::invalid_argument(std::format(
            "ca::cuda::run_batch: fields of {} cells don't fit into {} bytes of "
            "shared memory", max_cells, shared_limit));

    // Upload, run, download
    auto d_runs = DeviceBuffer<DeviceRun>{device_runs};
    auto d_maps = DeviceBuffer<State>{maps};
    auto d_weights = DeviceBuffer<uint32_t>{weights};
    auto d_counters = DeviceBuffer<unsigned long long>{counters_size};
    auto d_frames = DeviceBuffer<State>{options.final_frames ? frames_size : 0};

    args.runs = d_runs.data();
    args.maps = d_maps.data();
    args.weights = d_weights.data();
    args.counters = d_counters.data();
    args.frames = options.final_frames ? d_frames.data() : nullptr;

    check(detail::launch_batch_kernel(args), "kernel launch");
    check(cudaDeviceSynchronize(), "kernel execution");

    auto counters = d_counters.download();
    auto result = BatchResult{};
    result.activity.reserve(runs.size());
    for (size_t r=0; r<runs.size(); ++r)
    {
        const auto* c = counters.data() + device_runs[r].counters_offset;
        auto bins = size_t{runs[r].time_bins};
        result.activity.push_back({
            .changed = {c, c + bins},
            .steps = {c + bins, c + 2*bins},
            .last_changed = c[2*bins]
        });
    }

    if (options.final_frames)
    {
        auto frames = d_frames.download();
        result.final_frames.reserve(runs.size());
        for (size_t r=0; r<runs.size(); ++r)
        {
            auto begin = frames.begin() + device_runs[r].frame_offset;
            result.final_frames.emplace_back(
                begin, begin + runs[r].size.cell_count());
        }
    }

    return result;
}

} // namespace ca::cuda
