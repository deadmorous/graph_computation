/** @file
 * @brief Tests for the Periods metric.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/metrics/periods.hpp"
#include "ca/run.hpp"

#include <gtest/gtest.h>


namespace {

auto run(const ca::RunSpec& spec) -> ca::Record
{
    auto metrics = std::vector<ca::metrics::MetricPtr>{};
    metrics.push_back(std::make_unique<ca::metrics::Periods>());
    ca::run(spec, metrics);
    auto record = ca::Record{};
    metrics[0]->finish(record);
    return record;
}

template <typename T>
auto get(const ca::Record& r, std::string_view name) -> T
{ return std::get<T>(*r.find(name)); }

auto spec(ca::SumRule rule, ca::InitSpec init) -> ca::RunSpec
{
    return {
        .rule = std::move(rule),
        .init = std::move(init),
        .seed = 1,
        .size = {32, 32},
        .steps = 64,
        .time_bins = 4
    };
}

} // anonymous namespace


TEST(Ca_Periods, Frozen)
{
    auto r = run(spec(
        {.state_count = 2, .map9 = std::vector<ca::State>(9, ca::NoChange)},
        {.weights = {1, 1}}));
    EXPECT_EQ(get<int64_t>(r, "dominant_period"), 1);
    EXPECT_EQ(get<std::vector<double>>(r, "period_hist_final")[1], 1);
    EXPECT_EQ(get<int64_t>(r, "best_lag"), 1);
    EXPECT_EQ(get<double>(r, "best_lag_activity"), 0);
    for (auto v : get<std::vector<double>>(r, "filtered_activity"))
        EXPECT_EQ(v, 0);
}

TEST(Ca_Periods, Period2)
{
    // Every cell flips every step.
    auto r = run(spec(
        {.state_count = 2, .count_self = true,
         .map9 = {1, 1, 1, 1, 1, 0, 0, 0, 0, 0}},
        {.weights = {1}}));
    EXPECT_EQ(get<int64_t>(r, "dominant_period"), 2);
    EXPECT_EQ(get<std::vector<double>>(r, "period_hist_final")[2], 1);
    EXPECT_EQ(get<int64_t>(r, "best_lag"), 2);
    EXPECT_EQ(get<double>(r, "best_lag_activity"), 0);
    auto lag_activity = get<std::vector<double>>(r, "lag_activity");
    ASSERT_EQ(lag_activity.size(), ca::metrics::Periods::MaxLag);
    for (uint32_t p=1; p<=ca::metrics::Periods::MaxLag; ++p)
        EXPECT_EQ(lag_activity[p-1], p % 2 == 1 ? 1 : 0) << "lag " << p;
}

TEST(Ca_Periods, Chaotic)
{
    // Parity of the neighborhood including self: chaotic from a random start.
    auto r = run(spec(
        {.state_count = 2, .count_self = true,
         .map9 = {0, 1, 0, 1, 0, 1, 0, 1, 0, 1}},
        {.weights = {1, 1}}));
    auto hist = get<std::vector<double>>(r, "period_hist_final");
    EXPECT_GT(hist[0], 0.9);
    EXPECT_EQ(get<int64_t>(r, "dominant_period"), 0);
    EXPECT_GT(get<double>(r, "best_lag_activity"), 0.3);
}

TEST(Ca_Periods, ShortRun)
{
    // Lags longer than the run are not measured and don't win.
    auto s = spec(
        {.state_count = 2, .map9 = std::vector<ca::State>(9, ca::NoChange)},
        {.weights = {1, 1}});
    s.steps = 3;
    s.time_bins = 1;
    auto r = run(s);
    EXPECT_EQ(get<int64_t>(r, "best_lag"), 1);
    // Cells repeated only 3 times: not enough to call them periodic.
    EXPECT_EQ(get<std::vector<double>>(r, "period_hist_final")[0], 1);
}
