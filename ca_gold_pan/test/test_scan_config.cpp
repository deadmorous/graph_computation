/** @file
 * @brief Tests for scan configuration parsing.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca_gold_pan/scan_config.hpp"

#include "ca/metrics/metric.hpp"
#include "ca/rule_code.hpp"

#include <gtest/gtest.h>


using namespace ca_gold_pan;

namespace {

const auto examples_dir = std::filesystem::path{CA_GOLD_PAN_EXAMPLES_DIR};

} // anonymous namespace


TEST(CaGoldPan_ScanConfig, Full)
{
    auto config = parse_scan_config(R"(
name: test
rules:
  - 2n:00-100000
  - file: rules/2-state/fillers/fractal_filler-1.rul
  - dir: rules/4-state
initial_conditions:
  - name: fill
    weights: uniform
  - name: pixel
    region: square
    radius: 0
    outer_state: 0
    weights: [0, 1]
  - name: disk
    region: disk
    radius: 5
    weights: [3, 1]
sizes: [64, [32, 16]]
seeds: {count: 3}
steps: 100
time_bins: 10
metrics: [activity]
)", examples_dir);

    EXPECT_EQ(config.name, "test");

    ASSERT_GE(config.rules.size(), 3);
    EXPECT_EQ(ca::rule_code(config.rules[0].rule), "2n:00-100000");
    EXPECT_EQ(config.rules[0].origin, "inline");
    EXPECT_EQ(config.rules[1].origin, "rules/2-state/fillers/fractal_filler-1.rul");
    EXPECT_EQ(config.rules[1].rule.state_count, 2);
    for (size_t i=2; i<config.rules.size(); ++i)
    {
        EXPECT_TRUE(config.rules[i].origin.starts_with("rules/4-state/"));
        EXPECT_EQ(config.rules[i].rule.state_count, 4);
    }

    ASSERT_EQ(config.inits.size(), 3);
    EXPECT_TRUE(config.inits[0].uniform_weights);
    EXPECT_EQ(config.inits[1].spec.region, ca::InitRegion::Square);
    EXPECT_EQ(config.inits[1].spec.weights, (std::vector<uint32_t>{0, 1}));
    EXPECT_EQ(config.inits[2].spec.region, ca::InitRegion::Disk);
    EXPECT_EQ(config.inits[2].spec.radius, 5);

    ASSERT_EQ(config.sizes.size(), 2);
    EXPECT_EQ(config.sizes[0], (ca::Size{64, 64}));
    EXPECT_EQ(config.sizes[1], (ca::Size{32, 16}));
    EXPECT_EQ(config.seeds, (std::vector<uint64_t>{1, 2, 3}));
    EXPECT_EQ(config.steps, 100);
    EXPECT_EQ(config.time_bins, 10);
    EXPECT_EQ(config.metrics, (std::vector<std::string>{"activity"}));
}

TEST(CaGoldPan_ScanConfig, Defaults)
{
    auto config = parse_scan_config(R"(
name: test
rules: [2n:00-100000]
initial_conditions: [{name: fill, weights: [1, 1]}]
sizes: [64]
seeds: [5, 7]
steps: 100
)", {});
    EXPECT_EQ(config.time_bins, 16);
    auto all = ca::metrics::metric_names();
    EXPECT_EQ(config.metrics, (std::vector<std::string>{all.begin(), all.end()}));
    EXPECT_EQ(config.seeds, (std::vector<uint64_t>{5, 7}));
}

TEST(CaGoldPan_ScanConfig, ForStates)
{
    auto init = ScanInit{.name = "u", .uniform_weights = true};
    EXPECT_EQ(init.for_states(3)->weights, (std::vector<uint32_t>{1, 1, 1}));

    init = ScanInit{.name = "p", .spec = {.weights = {0, 0, 1}}};
    EXPECT_FALSE(init.for_states(2));
    EXPECT_TRUE(init.for_states(3));

    init.spec.outer_state = 3;
    EXPECT_FALSE(init.for_states(3));
    EXPECT_TRUE(init.for_states(4));
}

TEST(CaGoldPan_ScanConfig, Errors)
{
    auto base = std::string{R"(
name: test
initial_conditions: [{name: fill, weights: [1, 1]}]
sizes: [64]
seeds: [1]
steps: 100
)"};
    auto parse = [&](std::string_view extra)
    { return parse_scan_config(base + std::string{extra}, examples_dir); };

    EXPECT_NO_THROW(parse("rules: [2n:00-100000]"));
    EXPECT_THROW(parse(""), std::runtime_error);
    EXPECT_THROW(parse("rules: [2n:00-10000]"), std::runtime_error);
    EXPECT_THROW(parse("rules: [{file: nonexistent.rul}]"), std::runtime_error);
    EXPECT_THROW(parse("rules: [{dir: images}]"), std::runtime_error);
    EXPECT_THROW(parse("rules: [{x: 1}]"), std::runtime_error);
    EXPECT_THROW(parse("rules: [2n:00-100000]\nmetrics: [nonexistent]"),
                 std::runtime_error);
    EXPECT_THROW(parse("rules: [2n:00-100000]\ntime_bins: 101"),
                 std::runtime_error);
    EXPECT_THROW(parse_scan_config("[", {}), std::runtime_error);

    try {
        parse("rules:\n  - 2n:00-100000\n  - 2n:bad");
        FAIL() << "no exception";
    }
    catch (const std::runtime_error& e) {
        EXPECT_NE(std::string{e.what()}.find("line 9"), std::string::npos)
            << e.what();
    }
}
