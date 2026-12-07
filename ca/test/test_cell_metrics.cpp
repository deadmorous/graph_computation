/** @file
 * @brief Tests for per-cell metric functions and fixed-point entropy sums.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/cell/metrics.hpp"
#include "ca/metrics/context_entropy.hpp"

#include <gtest/gtest.h>

#include <cmath>


TEST(Ca_CellMetrics, CycleDetector)
{
    auto d = ca::cell::CycleDetector{};
    d.reset(10);
    d.observe(1, 11);
    d.observe(2, 12);
    EXPECT_EQ(d.period, 0);
    d.observe(3, 11);
    EXPECT_EQ(d.period, 2);
    EXPECT_EQ(d.start, 1);
    d.observe(4, 10);   // ignored once a cycle is found
    EXPECT_EQ(d.period, 2);

    // Repeats farther back than MaxPeriod are not detected.
    d.reset(0);
    constexpr auto P = ca::cell::CycleDetector::MaxPeriod;
    for (uint32_t t=1; t<=P; ++t)
        d.observe(t, t);
    d.observe(P + 1, 0);
    EXPECT_EQ(d.period, 0);
    d.observe(P + 2, 2);
    EXPECT_EQ(d.period, P);
    EXPECT_EQ(d.start, 2);
}

TEST(Ca_CellMetrics, Repeats)
{
    using ca::cell::update_repeat;
    EXPECT_EQ(update_repeat(0, true), 1);
    EXPECT_EQ(update_repeat(254, true), 255);
    EXPECT_EQ(update_repeat(255, true), 255);
    EXPECT_EQ(update_repeat(17, false), 0);

    // Lags 1..8 with stride 1
    uint8_t r[ca::cell::MaxLag] = {7, 8, 0, 0, 0, 0, 0, 0};
    EXPECT_EQ(ca::cell::cell_period(r, 1), 2);     // lag 1 needs 8
    r[0] = 8;
    EXPECT_EQ(ca::cell::cell_period(r, 1), 1);
    uint8_t q[ca::cell::MaxLag] = {0, 0, 0, 0, 9, 10, 0, 0};
    EXPECT_EQ(ca::cell::cell_period(q, 1), 0);     // lag 5 needs 10
    q[4] = 10;
    EXPECT_EQ(ca::cell::cell_period(q, 1), 5);
}

TEST(Ca_CellMetrics, BlockMajority)
{
    using ca::cell::block_majority;
    EXPECT_EQ(block_majority(1, 0, 0, 0), 0);
    EXPECT_EQ(block_majority(1, 0, 0, 1), 1);   // tie: top-left wins
    EXPECT_EQ(block_majority(0, 1, 1, 0), 0);
    EXPECT_EQ(block_majority(3, 2, 1, 2), 2);
    EXPECT_EQ(block_majority(3, 2, 1, 0), 3);
}

TEST(Ca_CellMetrics, ContextBins)
{
    using ca::cell::context_bin;
    using ca::cell::context_bin_count;
    EXPECT_EQ(context_bin_count(2), 16);
    EXPECT_EQ(context_bin_count(10), 10000);
    EXPECT_EQ(context_bin_count(11), ca::cell::MaxContextBins / 11);
    EXPECT_EQ(context_bin(1, 0, 1, 1, 2, 16), 0b1011);
    EXPECT_LT(context_bin(10, 9, 8, 7, 11, context_bin_count(11)),
              context_bin_count(11));
}

TEST(Ca_CellMetrics, Clogc)
{
    using ca::metrics::clogc;
    EXPECT_EQ(clogc(0), 0);
    EXPECT_EQ(clogc(1), 0);
    EXPECT_EQ(clogc(2), 2 << 24);
    EXPECT_EQ(clogc(1024), int64_t{10240} << 24);
    EXPECT_NEAR(static_cast<double>(clogc(3)) / ca::metrics::ClogcScale,
                3 * std::log2(3.), 1e-7);
}
