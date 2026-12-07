/** @file
 * @brief Tests the CUDA batch against the CPU reference.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca_cuda/batch.hpp"

#include <gtest/gtest.h>

#include <random>


namespace {

auto random_runs(size_t count, uint32_t seed) -> std::vector<ca::RunSpec>
{
    auto rng = std::mt19937{seed};
    auto pick = [&](int lo, int hi)
    { return std::uniform_int_distribution<int>(lo, hi)(rng); };

    auto sizes = std::vector<ca::Size>{
        {1, 1}, {2, 3}, {5, 1}, {16, 16}, {37, 23}, {64, 64}, {128, 96}, {200, 200}};
    auto regions = std::vector<ca::InitRegion>{
        ca::InitRegion::Whole, ca::InitRegion::Disk, ca::InitRegion::Square};

    auto result = std::vector<ca::RunSpec>{};
    for (size_t i=0; i<count; ++i)
    {
        auto k = static_cast<uint8_t>(pick(2, 10));
        auto count_self = pick(0, 1) == 1;
        auto rule = ca::SumRule{.state_count = k, .count_self = count_self};
        rule.map9.resize(ca::required_map_size(k, count_self, 9));
        for (auto& v : rule.map9)
        {
            auto x = pick(0, k);
            v = static_cast<ca::State>(x == k ? ca::NoChange : x);
        }

        auto weights = std::vector<uint32_t>(pick(1, k));
        for (auto& w : weights)
            w = pick(0, 3);
        weights[0] += 1;

        auto steps = static_cast<uint32_t>(pick(1, 300));
        result.push_back({
            .rule = std::move(rule),
            .init = {
                .region = regions[pick(0, 2)],
                .radius = static_cast<uint32_t>(pick(0, 20)),
                .outer_state = static_cast<ca::State>(pick(0, k-1)),
                .weights = std::move(weights)
            },
            .seed = static_cast<uint64_t>(pick(0, 1000000)),
            .size = sizes[pick(0, sizes.size() - 1)],
            .steps = steps,
            .time_bins = static_cast<uint32_t>(pick(1, std::min(16u, steps)))
        });
    }
    return result;
}

} // anonymous namespace


TEST(CaCuda_Batch, MatchesCpu)
{
    if (!ca::cuda::device_available())
        GTEST_SKIP() << "No CUDA device";

    auto runs = random_runs(300, 2026);
    auto gpu = ca::cuda::run_batch(runs, {.final_frames = true});
    ASSERT_EQ(gpu.activity.size(), runs.size());
    ASSERT_EQ(gpu.final_frames.size(), runs.size());

    for (size_t i=0; i<runs.size(); ++i)
    {
        auto metrics = std::vector<ca::metrics::MetricPtr>{};
        metrics.push_back(std::make_unique<ca::metrics::Activity>());
        auto final_frame = ca::run(runs[i], metrics);
        const auto& activity =
            static_cast<const ca::metrics::Activity&>(*metrics[0]).counters();

        ASSERT_EQ(gpu.final_frames[i], final_frame) << "run " << i;
        ASSERT_EQ(gpu.activity[i], activity) << "run " << i;

        // The records are then identical too.
        auto info = ca::metrics::RunInfo{
            .size = runs[i].size,
            .state_count = runs[i].rule.state_count,
            .step_count = runs[i].steps,
            .time_bins = runs[i].time_bins
        };
        auto cpu_record = ca::Record{};
        auto gpu_record = ca::Record{};
        ca::metrics::finalize(activity, info, cpu_record);
        ca::metrics::finalize(gpu.activity[i], info, gpu_record);
        ASSERT_EQ(ca::to_json(gpu_record), ca::to_json(cpu_record));
    }
}

TEST(CaCuda_Batch, Errors)
{
    if (!ca::cuda::device_available())
        GTEST_SKIP() << "No CUDA device";

    auto run = ca::RunSpec{
        .rule = {.state_count = 2, .map9 = {0, 0, ca::NoChange, 1, 0, 0, 0, 0, 0}},
        .size = {1024, 1024}
    };
    EXPECT_THROW(ca::cuda::run_batch({&run, 1}), std::invalid_argument);

    run.size = {64, 64};
    run.topology = ca::Topology::Rect;
    EXPECT_THROW(ca::cuda::run_batch({&run, 1}), std::invalid_argument);

    run.topology = ca::Topology::Torus;
    run.init.weights = {1, 1, 1};
    EXPECT_THROW(ca::cuda::run_batch({&run, 1}), std::invalid_argument);

    EXPECT_TRUE(ca::cuda::run_batch({}).activity.empty());
}
