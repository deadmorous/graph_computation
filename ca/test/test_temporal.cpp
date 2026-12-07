/** @file
 * @brief Tests for temporal mutual information and shift matching.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/metrics/temporal.hpp"

#include "ca/run.hpp"
#include "ca/step.hpp"

#include <gtest/gtest.h>

#include <cmath>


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

const auto frozen = ca::SumRule{
    .state_count = 2, .map9 = std::vector<ca::State>(9, ca::NoChange)};

const auto parity = ca::SumRule{
    .state_count = 2, .count_self = true, .map9 = {0, 1, 0, 1, 0, 1, 0, 1, 0, 1}};

const auto life = ca::SumRule{
    .state_count = 2, .map9 = {0, 0, ca::NoChange, 1, 0, 0, 0, 0, 0}};

} // anonymous namespace


TEST(Ca_Temporal, MutualInformation)
{
    auto spec = ca::RunSpec{
        .rule = frozen,
        .init = {.weights = {1, 1}},
        .seed = 1,
        .size = {64, 64},
        .steps = 32,
        .time_bins = 4
    };
    auto r = run<ca::metrics::TemporalMutualInformation>(spec);
    for (auto v : get<std::vector<double>>(r, "temporal_mi_final"))
        EXPECT_NEAR(v, 1, 1e-3);
    for (auto v : get<std::vector<double>>(r, "temporal_mi_lag1"))
        EXPECT_NEAR(v, 1, 1e-3);

    spec.rule = parity;
    r = run<ca::metrics::TemporalMutualInformation>(spec);
    for (auto v : get<std::vector<double>>(r, "temporal_mi_final"))
        EXPECT_LT(v, 0.01);

    // Uniform field
    spec.rule = frozen;
    spec.init.weights = {1};
    r = run<ca::metrics::TemporalMutualInformation>(spec);
    EXPECT_EQ(get<std::vector<double>>(r, "temporal_mi_final")[0], 0);

    // Lags longer than the run are not measured
    spec.steps = 3;
    spec.time_bins = 1;
    r = run<ca::metrics::TemporalMutualInformation>(spec);
    auto mi = get<std::vector<double>>(r, "temporal_mi_final");
    EXPECT_FALSE(std::isnan(mi[1]));    // lag 2
    EXPECT_TRUE(std::isnan(mi[2]));     // lag 4
    EXPECT_TRUE(std::isnan(mi[3]));     // lag 8
}

TEST(Ca_Temporal, ShiftMatchingGlider)
{
    // InitSpec can't make a glider, so step Life from one and feed the
    // frames to the metric directly. The glider moves by (1, 1) every 4 steps.
    auto size = ca::Size{32, 32};
    auto glider = [&](int x0, int y0)
    {
        auto f = std::vector<ca::State>(size.cell_count(), 0);
        auto set = [&](int x, int y) { f[(y % 32) * 32 + x % 32] = 1; };
        set(x0+1, y0);
        set(x0+2, y0+1);
        set(x0,   y0+2);
        set(x0+1, y0+2);
        set(x0+2, y0+2);
        return f;
    };

    auto info = ca::metrics::RunInfo{
        .size = size, .state_count = 2, .step_count = 16, .time_bins = 1,
        .rule = &life};
    auto m = ca::metrics::ShiftMatching{};
    auto frame = glider(4, 4);
    m.start(info, frame);
    auto next = frame;
    for (uint32_t t=1; t<=16; ++t)
    {
        ca::step(next, frame, size, life, ca::Topology::Torus);
        m.step(t, frame, next);
        frame.swap(next);
    }
    auto r = ca::Record{};
    m.finish(r);

    EXPECT_EQ(get<double>(r, "shift_match_final"), 1);
    EXPECT_EQ(get<int64_t>(r, "shift_match_final_lag"), 4);
    EXPECT_EQ(get<int64_t>(r, "shift_match_final_dx"), 1);
    EXPECT_EQ(get<int64_t>(r, "shift_match_final_dy"), 1);
    EXPECT_LT(get<double>(r, "shift_match_zero_final"), 1);
}

TEST(Ca_Temporal, ShiftMatchingStill)
{
    // Frozen noise: everything matches at zero shift, much less elsewhere.
    auto spec = ca::RunSpec{
        .rule = frozen,
        .init = {.weights = {3, 1}},
        .seed = 2,
        .size = {64, 64},
        .steps = 16,
        .time_bins = 2
    };
    auto r = run<ca::metrics::ShiftMatching>(spec);
    EXPECT_EQ(get<double>(r, "shift_match_zero_final"), 1);
    EXPECT_LT(get<double>(r, "shift_match_final"), 0.4);
    EXPECT_EQ(get<std::vector<double>>(r, "shift_match").size(), 2);

    // Uniform: no objects
    spec.init.weights = {1};
    r = run<ca::metrics::ShiftMatching>(spec);
    EXPECT_EQ(get<double>(r, "shift_match_final"), 0);
}
