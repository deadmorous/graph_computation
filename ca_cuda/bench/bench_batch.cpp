/** @file
 * @brief Throughput of the CUDA batch vs. the CPU (activity metric only).
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca_cuda/batch.hpp"

#include <atomic>
#include <chrono>
#include <cstdlib>
#include <format>
#include <iostream>
#include <random>
#include <thread>


namespace {

auto make_runs(size_t count, uint8_t k, ca::Size size, uint32_t steps)
    -> std::vector<ca::RunSpec>
{
    auto rng = std::mt19937{1};
    auto result = std::vector<ca::RunSpec>{};
    for (size_t i=0; i<count; ++i)
    {
        auto rule = ca::SumRule{.state_count = k};
        rule.map9.resize(ca::required_map_size(k, false, 9));
        for (auto& v : rule.map9)
        {
            auto x = std::uniform_int_distribution<int>(0, k)(rng);
            v = static_cast<ca::State>(x == k ? ca::NoChange : x);
        }
        result.push_back({
            .rule = std::move(rule),
            .init = {.weights = std::vector<uint32_t>(k, 1)},
            .seed = i,
            .size = size,
            .steps = steps
        });
    }
    return result;
}

auto seconds_since(std::chrono::steady_clock::time_point t0) -> double
{
    return std::chrono::duration<double>(
        std::chrono::steady_clock::now() - t0).count();
}

auto cpu_batch(const std::vector<ca::RunSpec>& runs) -> void
{
    auto next = std::atomic<size_t>{0};
    auto work = [&]
    {
        for (auto i = next++; i < runs.size(); i = next++)
        {
            auto metrics = std::vector<ca::metrics::MetricPtr>{};
            metrics.push_back(std::make_unique<ca::metrics::Activity>());
            ca::run(runs[i], metrics);
        }
    };
    auto threads = std::vector<std::jthread>{};
    for (unsigned t=1; t<std::thread::hardware_concurrency(); ++t)
        threads.emplace_back(work);
    work();
}

} // anonymous namespace


int main(int argc, char* argv[])
{
    auto run_count = argc > 1 ? std::strtoul(argv[1], nullptr, 10) : 4096ul;
    auto steps = 1000u;

    std::cout << std::format(
        "GPU: {}; CPU: {} threads; {} runs x {} steps per case\n",
        ca::cuda::device_name(), std::thread::hardware_concurrency(),
        run_count, steps);

    for (auto [k, side] : {std::pair{2, 64}, {2, 128}, {5, 128}, {10, 128}, {3, 200}})
    {
        auto size = ca::Size{uint32_t(side), uint32_t(side)};
        auto runs = make_runs(run_count, static_cast<uint8_t>(k), size, steps);
        auto cell_steps = double(run_count) * size.cell_count() * steps;

        ca::cuda::run_batch(std::span{runs}.first(1));    // warm-up
        auto t0 = std::chrono::steady_clock::now();
        ca::cuda::run_batch(runs);
        auto gpu_s = seconds_since(t0);

        // The CPU gets a quarter of the runs, to keep the benchmark short.
        auto cpu_runs = std::vector(runs.begin(), runs.begin() + run_count / 4);
        t0 = std::chrono::steady_clock::now();
        cpu_batch(cpu_runs);
        auto cpu_s = seconds_since(t0) * 4;

        std::cout << std::format(
            "k={:2} {:3}x{:3}: GPU {:6.2f} s, {:7.2f} Gcell/s | "
            "CPU {:6.2f} s, {:6.2f} Gcell/s | GPU/CPU {:5.1f}x\n",
            k, side, side,
            gpu_s, cell_steps / gpu_s * 1e-9,
            cpu_s, cell_steps / cpu_s * 1e-9,
            cpu_s / gpu_s);
    }
}
