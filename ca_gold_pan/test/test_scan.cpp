/** @file
 * @brief Tests for running scans.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca_gold_pan/scan.hpp"

#include <gtest/gtest.h>


using namespace ca_gold_pan;

namespace {

auto test_config() -> ScanConfig
{
    return parse_scan_config(R"(
name: test
rules:
  - 2n:00-100000
  - 3n:0-21--0120012-012
initial_conditions:
  - name: fill
    weights: uniform
  - name: pixel-2
    region: square
    weights: [0, 0, 1]
sizes: [16, [24, 8]]
seeds: {count: 3}
steps: 40
time_bins: 4
)", {});
}

} // anonymous namespace


TEST(CaGoldPan_Scan, ExpandRuns)
{
    auto config = test_config();
    auto runs = expand_runs(config);

    // 2-state rule: only 'fill' applies; 3-state rule: both.
    ASSERT_EQ(runs.size(), (1 + 2) * 2 * 3);

    auto id = run_id(runs[0]);
    EXPECT_EQ(std::get<std::string>(*id.find("rule")), "2n:00-100000");
    EXPECT_EQ(std::get<std::string>(*id.find("init")), "fill");
    EXPECT_EQ(std::get<int64_t>(*id.find("width")), 16);
    EXPECT_EQ(std::get<int64_t>(*id.find("seed")), 1);
    EXPECT_EQ(std::get<int64_t>(*id.find("steps")), 40);

    EXPECT_EQ(std::get<int64_t>(*run_id(runs[1]).find("seed")), 2);
    EXPECT_EQ(std::get<int64_t>(*run_id(runs[3]).find("height")), 8);
    EXPECT_EQ(std::get<std::string>(*run_id(runs.back()).find("init")), "pixel-2");
    EXPECT_EQ(runs.back().spec.init.weights, (std::vector<uint32_t>{0, 0, 1}));
}

TEST(CaGoldPan_Scan, SameResultOnAnyThreadCount)
{
    auto config = test_config();
    auto runs = expand_runs(config);

    auto scan = [&](unsigned threads)
    {
        auto lines = std::vector<std::string>{};
        run_scan(runs, config.metrics, threads,
                 [&](const ca::Record& r) { lines.push_back(ca::to_json(r)); });
        return lines;
    };

    auto single = scan(1);
    ASSERT_EQ(single.size(), runs.size());
    EXPECT_EQ(scan(7), single);
    for (size_t i=0; i<runs.size(); ++i)
        EXPECT_EQ(ca::to_json(evaluate(runs[i], config.metrics)), single[i]);
}

TEST(CaGoldPan_Scan, ErrorsPropagate)
{
    auto config = test_config();
    auto runs = expand_runs(config);
    runs[2].spec.steps = 0;
    EXPECT_THROW(
        run_scan(runs, config.metrics, 4, [](const ca::Record&) {}),
        std::invalid_argument);
}
