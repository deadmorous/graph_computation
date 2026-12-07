/** @file
 * @brief Tests for damage spreading and growth.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/metrics/damage.hpp"
#include "ca/metrics/growth.hpp"

#include "ca/cell/metrics.hpp"
#include "ca/run.hpp"

#include <gtest/gtest.h>


namespace {

template <typename M>
auto run(const ca::RunSpec& spec) -> ca::Record
{
    auto metrics = std::vector<ca::metrics::MetricPtr>{};
    metrics.push_back(std::make_unique<M>());
    ca::run(spec, metrics);
    auto r = ca::Record{};
    metrics[0]->finish(r);
    return r;
}

template <typename T>
auto get(const ca::Record& r, std::string_view name) -> T
{ return std::get<T>(*r.find(name)); }

auto spec(ca::SumRule rule, ca::InitSpec init) -> ca::RunSpec
{
    return {
        .rule = std::move(rule),
        .init = std::move(init),
        .seed = 5,
        .size = {64, 64},
        .steps = 40,
        .time_bins = 4
    };
}

} // anonymous namespace


TEST(Ca_Damage, Perturbations)
{
    EXPECT_EQ(ca::cell::damage_count(10), 1);
    EXPECT_EQ(ca::cell::damage_count(4096), 16);
    for (uint32_t j=0; j<100; ++j)
    {
        auto d = ca::cell::damage(7, j, 1000, 3);
        EXPECT_LT(d.index, 1000);
        EXPECT_GE(d.offset, 1);
        EXPECT_LE(d.offset, 2);
    }
}

TEST(Ca_Damage, OrderedChaoticFrozen)
{
    // Frozen: the damage stays as it was.
    auto r = run<ca::metrics::DamageSpreading>(spec(
        {.state_count = 2, .map9 = std::vector<ca::State>(9, ca::NoChange)},
        {.weights = {1, 1}}));
    auto initial = get<double>(r, "damage_initial");
    EXPECT_GT(initial, 0);
    EXPECT_LE(initial, 16. / 4096);
    EXPECT_EQ(get<double>(r, "damage_final"), initial);
    EXPECT_EQ(get<int64_t>(r, "damage_healed_at"), -1);

    // Everything dies: healed on step 1.
    r = run<ca::metrics::DamageSpreading>(spec(
        {.state_count = 2, .map9 = std::vector<ca::State>(9, 0)},
        {.weights = {1, 1}}));
    EXPECT_EQ(get<int64_t>(r, "damage_healed_at"), 1);
    EXPECT_EQ(get<double>(r, "damage_final"), 0);

    // Parity: damage spreads (as sparse Sierpinski-like patterns: it is linear).
    r = run<ca::metrics::DamageSpreading>(spec(
        {.state_count = 2, .count_self = true,
         .map9 = {0, 1, 0, 1, 0, 1, 0, 1, 0, 1}},
        {.weights = {1, 1}}));
    EXPECT_GT(get<double>(r, "damage_final"), 5 * initial);
    EXPECT_EQ(get<std::vector<double>>(r, "damage").size(), 4);
}

TEST(Ca_Damage, NeedsRule)
{
    auto m = ca::metrics::DamageSpreading{};
    auto frame = std::vector<ca::State>(4, 0);
    EXPECT_THROW(m.start({.size = {2, 2}, .state_count = 2, .step_count = 1,
                          .time_bins = 1}, frame),
                 std::invalid_argument);
}

TEST(Ca_Growth, Pixel)
{
    // Chaotic squares grows by one cell per step from a single pixel.
    auto pixel = ca::InitSpec{
        .region = ca::InitRegion::Square, .radius = 0, .weights = {0, 1}};
    auto r = run<ca::metrics::Growth>(spec(
        {.state_count = 2, .map9 = {0, 1, 1, 1, 1, 1, 1, 1, 0}}, pixel));
    auto extent = get<std::vector<double>>(r, "extent");
    ASSERT_EQ(extent.size(), 4);
    EXPECT_EQ(extent[0], 10. / 32);
    EXPECT_EQ(extent[1], 20. / 32);
    EXPECT_EQ(get<double>(r, "extent_final"), 1);
    auto occupied = get<std::vector<double>>(r, "occupied");
    EXPECT_GT(occupied[1], occupied[0]);
    EXPECT_GT(get<std::vector<double>>(r, "gyration")[1], 0);

    // A frozen pixel stays a pixel at the center.
    r = run<ca::metrics::Growth>(spec(
        {.state_count = 2, .map9 = std::vector<ca::State>(9, ca::NoChange)}, pixel));
    EXPECT_EQ(get<double>(r, "occupied_final"), 1. / 4096);
    EXPECT_EQ(get<double>(r, "extent_final"), 0);
    EXPECT_EQ(get<std::vector<double>>(r, "gyration").back(), 0);

    // Nothing occupied
    r = run<ca::metrics::Growth>(spec(
        {.state_count = 2, .map9 = std::vector<ca::State>(9, 0)}, pixel));
    EXPECT_EQ(get<double>(r, "occupied_final"), 0);
    EXPECT_EQ(get<std::vector<double>>(r, "gyration").back(), 0);
}
