/** @file
 * @brief Tests of the named dull tests.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/dull.hpp"

#include "ca/cycle_replay.hpp"
#include "ca/run.hpp"

#include <gtest/gtest.h>

#include <cmath>
#include <limits>


namespace {

auto info(uint16_t side) -> ca::metrics::RunInfo
{
    return {.size = {side, side}, .state_count = 3, .step_count = 1000, .time_bins = 6};
}

auto cycling(int64_t start, int64_t period, double dominant) -> ca::Record
{
    auto r = ca::Record{};
    r.set("cycle_start", start);
    r.set("cycle_period", period);
    r.set("dominant_state_frac_final", dominant);
    return r;
}

auto series(double v) -> std::vector<double>
{ return std::vector<double>(6, v); }

// Noise-like chaos with three equally common states: noise activity 2/3. Six time
// bins: the tail is the last two; the first bins don't count.
auto chaos() -> ca::Record
{
    auto r = cycling(-1, 0, 0.34);
    r.set("activity", std::vector<double>{0.1, 0.1, 0.1, 0.6, 0.6, 0.6});
    r.set("state_sumsq", series(1. / 3));
    r.set("spatial_corr_d1", series(0.05));
    r.set("temporal_mi_lag1", series(0.02));
    r.set("state_entropy", series(0.99));
    return r;
}

auto dull(const ca::dull::Test& test, const ca::Record& r, uint16_t side = 64) -> bool
{ return ca::dull::is_dull(test, r, info(side)); }

} // anonymous namespace


TEST(Ca_Dull, Names)
{
    EXPECT_EQ(ca::dull::test_names(), (std::vector<std::string_view>{"vanished", "chaotic"}));
    EXPECT_EQ(ca::dull::required_metrics("vanished"),
              (std::vector<std::string_view>{"global_cycle", "state_entropy"}));
    EXPECT_THROW(ca::dull::required_metrics("boring"), std::invalid_argument);
    EXPECT_THROW(dull("chaotic", cycling(-1, 0, 0.5)), std::invalid_argument);
}

TEST(Ca_Dull, Vanished)
{
    // Uniform: no cell off the dominant state, any period.
    EXPECT_TRUE(dull("vanished", cycling(500, 4, 1.)));
    // Blank: at most 4 cells off, still or blinking, at any time, on any size.
    EXPECT_TRUE(dull("vanished", cycling(500, 2, 1 - 4. / 4096)));
    EXPECT_TRUE(dull("vanished", cycling(500, 1, 1 - 4. / 16384), 128));
    EXPECT_FALSE(dull("vanished", cycling(500, 1, 1 - 5. / 16384), 128));
    EXPECT_FALSE(dull("vanished", cycling(500, 3, 1 - 1. / 4096)));
    // Early: within 20 steps, >= 99 % in one state.
    EXPECT_TRUE(dull("vanished", cycling(20, 2, 0.99)));
    EXPECT_FALSE(dull("vanished", cycling(21, 2, 0.99)));
    EXPECT_FALSE(dull("vanished", cycling(20, 2, 0.98)));
    // No cycle.
    EXPECT_FALSE(dull("vanished", cycling(-1, 0, 1.)));
}

TEST(Ca_Dull, Chaotic)
{
    EXPECT_TRUE(dull("chaotic", chaos()));

    auto r = chaos();
    r.set("cycle_start", int64_t{900});
    EXPECT_FALSE(dull("chaotic", r));

    // Activity 0.35 of noise's 2/3: 0.525 < 0.55.
    r = chaos();
    r.set("activity", series(0.35));
    EXPECT_FALSE(dull("chaotic", r));
    // The same activity with one dominant state (noise activity 0.5) is chaos.
    r.set("state_sumsq", series(0.5));
    EXPECT_TRUE(dull("chaotic", r));

    // Correlation and memory, in every bin of the tail.
    r = chaos();
    r.set("spatial_corr_d1", std::vector<double>{0.05, 0.05, 0.05, 0.05, -0.2, 0.05});
    EXPECT_FALSE(dull("chaotic", r));
    r = chaos();
    r.set("temporal_mi_lag1", std::vector<double>{0.02, 0.02, 0.02, 0.02, 0.02, 0.05});
    r.set("state_entropy", std::vector<double>{0.99, 0.99, 0.99, 0.99, 0.99, 0.4});
    EXPECT_FALSE(dull("chaotic", r));
    // A null value fails its condition.
    r = chaos();
    r.set("spatial_corr_d1",
          std::vector<double>{0, 0, 0, 0, std::numeric_limits<double>::quiet_NaN(), 0});
    EXPECT_FALSE(dull("chaotic", r));

    // Steadiness over the tail (2 of 6 bins): sd 0.0141 at mean 0.61 passes on 64x64
    // (limit 0.0183), not on 128x128 (0.0092).
    r = chaos();
    r.set("activity", std::vector<double>{0, 0, 0, 0, 0.6, 0.62});
    EXPECT_TRUE(dull("chaotic", r));
    EXPECT_FALSE(dull("chaotic", r, 128));
}

TEST(Ca_Dull, Parameters)
{
    using P = std::vector<std::pair<std::string_view, double>>;
    EXPECT_EQ(ca::dull::parameters("vanished"),
              (P{{"steps", 20}, {"dominant", 0.99}, {"period", 2}, {"cells", 4}}));
    EXPECT_EQ(ca::dull::parameters("chaotic"),
              (P{{"activity", 0.55}, {"corr", 0.2}, {"memory", 0.1}, {"steady", 0.03}}));

    // A remnant of 5 cells, or a period of 3, with parameters.
    auto five = cycling(500, 1, 1 - 5. / 4096);
    EXPECT_FALSE(dull("vanished", five));
    EXPECT_TRUE(dull({"vanished", {{"cells", 5}}}, five));
    EXPECT_TRUE(dull({"vanished", {{"period", 3}}}, cycling(500, 3, 1 - 1. / 4096)));

    // Chaos with MI/H 0.02 fails a memory threshold of 0.01.
    EXPECT_FALSE(dull({"chaotic", {{"memory", 0.01}}}, chaos()));
    EXPECT_TRUE(dull({"chaotic", {{"memory", 0.05}, {"corr", 0.1}}}, chaos()));

    EXPECT_THROW(dull({"chaotic", {{"boring", 1}}}, chaos()), std::invalid_argument);
    EXPECT_THROW(dull({"chaotic", {{"corr", 0.1}, {"corr", 0.2}}}, chaos()),
                 std::invalid_argument);
    EXPECT_THROW(dull({"chaotic", {{"corr", 1.5}}}, chaos()), std::invalid_argument);
    EXPECT_THROW(dull({"vanished", {{"period", 1.5}}}, five), std::invalid_argument);
    EXPECT_THROW(dull({"vanished", {{"cells", -1}}}, five), std::invalid_argument);
}

TEST(Ca_Dull, ChaoticOverBins)
{
    auto r = chaos();
    EXPECT_TRUE(ca::dull::chaotic_over_bins("chaotic", r, info(64), 3, 3));
    // The first bins: activity 0.1.
    EXPECT_FALSE(ca::dull::chaotic_over_bins("chaotic", r, info(64), 0, 3));
    EXPECT_THROW(ca::dull::chaotic_over_bins("chaotic", r, info(64), 4, 3),
                 std::invalid_argument);
    EXPECT_THROW(ca::dull::chaotic_over_bins("vanished", r, info(64), 3, 3),
                 std::invalid_argument);
}

TEST(Ca_Dull, ValidateStops)
{
    using ca::dull::Test;
    auto both = std::vector<Test>{"vanished", "chaotic"};
    auto metrics = std::vector<std::string>{
        "activity", "state_entropy", "global_cycle", "spatial_corr", "temporal_mi"};
    auto run = ca::metrics::RunInfo{
        .size = {64, 64}, .state_count = 3, .step_count = 1000, .time_bins = 16};
    auto check = [&](std::vector<Test> stops, std::vector<Test> drop = {"vanished", "chaotic"},
                     std::vector<std::string> m = {})
    { ca::dull::validate_stops(stops, drop, m.empty() ? metrics : m, run); };

    EXPECT_EQ(ca::dull::stop_names(), (std::vector<std::string_view>{"vanished", "chaotic"}));
    EXPECT_TRUE(ca::dull::stop_parameters("vanished").empty());
    EXPECT_NO_THROW(check(both));
    EXPECT_NO_THROW(check({{"chaotic", {{"at_bin", 15}, {"bins", 16}, {"memory", 0.1}}}}));

    EXPECT_THROW(check({"boring"}), std::invalid_argument);
    EXPECT_THROW(check({"chaotic", "chaotic"}), std::invalid_argument);
    EXPECT_THROW(check({"chaotic"}, {"vanished"}), std::invalid_argument);     // no drop test
    EXPECT_THROW(check({{"vanished", {{"cells", 5}}}}), std::invalid_argument);
    EXPECT_THROW(check({"vanished"}, {"vanished"}, {"global_cycle"}), std::invalid_argument);
    EXPECT_THROW(check({{"chaotic", {{"at_bin", 16}}}}), std::invalid_argument);
    EXPECT_THROW(check({{"chaotic", {{"bins", 1}}}}), std::invalid_argument);
    EXPECT_THROW(check({{"chaotic", {{"at_bin", 2}, {"bins", 4}}}}), std::invalid_argument);
    // No looser than the drop test.
    EXPECT_THROW(check({{"chaotic", {{"corr", 0.25}}}}), std::invalid_argument);
    EXPECT_THROW(check({{"chaotic", {{"activity", 0.5}}}}), std::invalid_argument);
    EXPECT_THROW(check({"chaotic"}, {"vanished", {"chaotic", {{"memory", 0.03}}}}),
                 std::invalid_argument);
    EXPECT_NO_THROW(check({"chaotic"}, {"vanished", {"chaotic", {{"memory", 0.2}}}}));
}

TEST(Ca_Dull, VanishedStop)
{
    // All-zero rule: everything dies on step 1; the replay finds the cycle when
    // its probe frame has moved past frame 1 (by frame 64 + 1).
    auto spec = ca::RunSpec{
        .rule = {.state_count = 2, .map9 = std::vector<ca::State>(9, 0)},
        .init = {.weights = {1, 1}},
        .seed = 1,
        .size = {16, 16},
        .steps = 200,
        .time_bins = 4
    };
    auto names = std::vector<std::string>{"global_cycle", "state_entropy"};
    auto make = [&]
    {
        auto m = std::vector<ca::metrics::MetricPtr>{};
        for (const auto& n : names)
            m.push_back(ca::metrics::make_metric(n));
        return m;
    };
    auto run_info = ca::metrics::RunInfo{
        .size = spec.size, .state_count = 2, .step_count = spec.steps,
        .time_bins = spec.time_bins};
    auto steps = std::vector<uint32_t>{};
    auto observer = [&](uint32_t t, std::span<const ca::State>) { steps.push_back(t); };

    auto metrics = make();
    auto stopper = ca::dull::Stopper{{"vanished"}, {"vanished"}, names, run_info};
    auto last = ca::run(spec, metrics, observer, &stopper);
    ASSERT_TRUE(stopper.stopped());
    EXPECT_EQ(stopper.stopped()->stop, 0);
    EXPECT_EQ(stopper.stopped()->drop, 0);
    EXPECT_GT(stopper.stopped()->step, 1);
    EXPECT_LE(stopper.stopped()->step, 1 + ca::CycleReplay::MaxPeriod + 1);
    EXPECT_EQ(steps.back(), stopper.stopped()->step);
    EXPECT_EQ(last, std::vector<ca::State>(256, 0));

    // A remnant the test keeps: no stop, the whole run.
    spec.rule.map9 = std::vector<ca::State>(9, ca::NoChange);
    steps.clear();
    metrics = make();
    auto keeper = ca::dull::Stopper{{"vanished"}, {"vanished"}, names, run_info};
    ca::run(spec, metrics, observer, &keeper);
    EXPECT_FALSE(keeper.stopped());
    EXPECT_EQ(steps.back(), 200);
}
