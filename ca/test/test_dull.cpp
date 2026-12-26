/** @file
 * @brief Tests of the named dull tests.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/dull.hpp"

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

auto dull(std::string_view test, const ca::Record& r, uint16_t side = 64) -> bool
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
