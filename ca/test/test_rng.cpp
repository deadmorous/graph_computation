/** @file
 * @brief Tests for the counter-based random numbers.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/rng.hpp"

#include <gtest/gtest.h>

#include <set>
#include <vector>


TEST(Ca_Rng, Mix64KnownAnswer)
{
    // The first output of SplitMix64 seeded with 0
    EXPECT_EQ(ca::mix64(0x9e3779b97f4a7c15ull), 0xe220a8397b1dcdafull);
}

TEST(Ca_Rng, Golden)
{
    // Changing these values breaks reproducibility of all scans.
    EXPECT_EQ(ca::counter_random(0, ca::RngStream::InitialState, 0),
              0x85c61a300ec70fa1ull);
    EXPECT_EQ(ca::counter_random(12345, ca::RngStream::InitialState, 678),
              0x79dcc91ebcbd3c8ull);
    EXPECT_EQ(ca::counter_random(12345, ca::RngStream::Damage, 678),
              0xd18d2fb998fdab7cull);
}

TEST(Ca_Rng, Distinct)
{
    auto values = std::set<uint64_t>{};
    for (uint64_t seed=0; seed<4; ++seed)
        for (auto stream : {ca::RngStream::InitialState, ca::RngStream::Damage})
            for (uint64_t i=0; i<1000; ++i)
                values.insert(ca::counter_random(seed, stream, i));
    EXPECT_EQ(values.size(), 8000);
}

TEST(Ca_Rng, UniformBelow)
{
    EXPECT_EQ(ca::uniform_below(0, 10), 0);
    EXPECT_EQ(ca::uniform_below(~uint64_t{}, 10), 9);
    EXPECT_EQ(ca::uniform_below(~uint64_t{}, 1), 0);

    constexpr uint32_t bound = 7;
    constexpr int n = 70000;
    auto counts = std::vector<int>(bound);
    for (uint64_t i=0; i<n; ++i)
    {
        auto u = ca::uniform_below(
            ca::counter_random(1, ca::RngStream::InitialState, i), bound);
        ASSERT_LT(u, bound);
        ++counts[u];
    }
    // Expected 10000 each, standard deviation ~93
    for (auto c : counts)
        EXPECT_NEAR(c, n / bound, 500);
}
