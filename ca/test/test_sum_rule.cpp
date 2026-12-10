/** @file
 * @brief Tests for ca::SumRule.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/sum_rule.hpp"

#include "ca/initial_state.hpp"
#include "ca/rng.hpp"
#include "ca/rule_code.hpp"
#include "ca/step.hpp"

#include <gtest/gtest.h>


TEST(Ca_SumRule, RequiredMapSize)
{
    EXPECT_EQ(ca::required_map_size(2, false, 9), 9);
    EXPECT_EQ(ca::required_map_size(2, true, 9), 10);
    EXPECT_EQ(ca::required_map_size(10, false, 9), 73);
    EXPECT_EQ(ca::required_map_size(10, true, 9), 82);
    EXPECT_EQ(ca::required_map_size(3, false, 6), 11);
    EXPECT_EQ(ca::required_map_size(3, true, 4), 9);
    EXPECT_EQ(ca::required_map_size(1, true, 9), 1);
    EXPECT_EQ(ca::required_map_size(255, true, 9), 2287);
}

TEST(Ca_SumRule, Validate)
{
    auto life = ca::SumRule{
        .state_count = 2,
        .count_self = false,
        .map9 = {0, 0, ca::NoChange, 1, 0, 0, 0, 0, 0}
    };
    EXPECT_NO_THROW(ca::validate(life, ca::Topology::Torus));

    // Rect needs map6 and map4
    EXPECT_THROW(ca::validate(life, ca::Topology::Rect), std::invalid_argument);
    life.map6 = {0, 0, ca::NoChange, 1, 0, 0};
    life.map4 = {0, 0, ca::NoChange, 1};
    EXPECT_NO_THROW(ca::validate(life, ca::Topology::Rect));

    // Longer maps are fine, shorter are not
    auto rule = life;
    rule.map9.push_back(0);
    EXPECT_NO_THROW(ca::validate(rule, ca::Topology::Torus));
    rule.count_self = true;
    EXPECT_NO_THROW(ca::validate(rule, ca::Topology::Torus));
    rule.map9.pop_back();
    EXPECT_THROW(ca::validate(rule, ca::Topology::Torus), std::invalid_argument);

    // Map values must be states or NoChange
    rule = life;
    rule.map9[0] = 2;
    EXPECT_THROW(ca::validate(rule, ca::Topology::Torus), std::invalid_argument);
    rule.map9[0] = 254;
    EXPECT_THROW(ca::validate(rule, ca::Topology::Torus), std::invalid_argument);

    // State count range
    rule = life;
    rule.state_count = 0;
    EXPECT_THROW(ca::validate(rule, ca::Topology::Torus), std::invalid_argument);
    rule.state_count = 255;
    EXPECT_THROW(ca::validate(rule, ca::Topology::Torus), std::invalid_argument);
    rule.map9.resize(ca::required_map_size(255, false, 9), 0);
    EXPECT_NO_THROW(ca::validate(rule, ca::Topology::Torus));
}

TEST(Ca_SumRule, NextState)
{
    auto map = std::vector<ca::State>{3, ca::NoChange, 0};
    EXPECT_EQ(ca::next_state(map.data(), 5, 0), 3);
    EXPECT_EQ(ca::next_state(map.data(), 5, 1), 5);
    EXPECT_EQ(ca::next_state(map.data(), 5, 2), 0);
}

namespace {

auto random_rule(uint8_t n, bool count_self, uint64_t seed) -> ca::SumRule
{
    auto rule = ca::SumRule{ .state_count = n, .count_self = count_self };
    for (auto [map, size] : { std::pair{&rule.map9, 9}, {&rule.map6, 6}, {&rule.map4, 4} })
    {
        auto count = ca::required_map_size(n, count_self, size);
        for (size_t i=0; i<count; ++i)
        {
            auto v = ca::uniform_below(
                ca::counter_random(seed, ca::RngStream::InitialState, map->size() + 100u * size),
                n + 1u);
            map->push_back(v == n ? ca::NoChange : static_cast<ca::State>(v));
        }
    }
    return rule;
}

auto flipped_field(std::vector<ca::State> f, uint8_t n) -> std::vector<ca::State>
{
    for (auto& v : f)
        v = static_cast<ca::State>(n - 1 - v);
    return f;
}

} // anonymous namespace

TEST(Ca_SumRule, FlipOfLife)
{
    auto life = ca::parse_rule_code("2n:00-100000");
    // f'(s) = flip(f(8 - s))
    EXPECT_EQ(ca::rule_code(ca::flip(life)), "2n:111110-11");
    EXPECT_EQ(ca::flip(ca::flip(life)), life);
}

TEST(Ca_SumRule, FlippedRunIsFlippedEvolution)
{
    auto size = ca::Size{ .width = 13, .height = 11 };
    for (auto topology : { ca::Topology::Torus, ca::Topology::Rect })
        for (uint8_t n : { 2, 3, 5 })
            for (auto cs : { false, true })
            {
                auto rule = random_rule(n, cs, 17u * n + cs);
                auto twin = ca::flip(rule);
                auto a = std::vector<ca::State>(size.cell_count());
                ca::generate_initial_state(a, size, ca::InitSpec{
                    .region = ca::InitRegion::Whole,
                    .weights = std::vector<uint32_t>(n, 1) }, 5);
                auto b = flipped_field(a, n);
                auto a1 = a;
                auto b1 = b;
                for (int t=0; t<20; ++t)
                {
                    ca::step(a1, a, size, rule, topology);
                    ca::step(b1, b, size, twin, topology);
                    std::swap(a, a1);
                    std::swap(b, b1);
                    ASSERT_EQ(b, flipped_field(a, n))
                        << "n=" << int{n} << " count_self=" << cs << " t=" << t;
                }
            }
}

TEST(Ca_SumRule, Canonical)
{
    for (uint8_t n : { 2, 3, 4, 10 })
        for (auto cs : { false, true })
            for (uint64_t seed=0; seed<20; ++seed)
            {
                auto rule = random_rule(n, cs, seed);
                auto c = ca::canonical(rule);
                auto t = ca::canonical(ca::flip(rule));
                EXPECT_EQ(c.rule, t.rule);
                EXPECT_EQ(ca::canonical(c.rule).rule, c.rule);
                EXPECT_FALSE(ca::canonical(c.rule).flipped);
                EXPECT_EQ(c.rule, c.flipped ? ca::flip(rule) : ca::canonical(c.rule).rule);
                if (rule != ca::flip(rule))
                {
                    EXPECT_NE(c.flipped, t.flipped);
                }
            }

    // Life: "00-..." < "1111...", so Life is canonical.
    auto life = ca::parse_rule_code("2n:00-100000");
    EXPECT_FALSE(ca::canonical(life).flipped);
    EXPECT_EQ(ca::canonical(ca::flip(life)).rule, life);
    EXPECT_TRUE(ca::canonical(ca::flip(life)).flipped);

    // A self-twin: identity-like rule "everything keeps its state".
    auto still = ca::parse_rule_code("2n:---------");
    EXPECT_EQ(ca::flip(still), still);
    EXPECT_FALSE(ca::canonical(still).flipped);

    // Maps longer than required are cut.
    auto padded = life;
    padded.map9.push_back(0);
    EXPECT_EQ(ca::canonical(padded).rule, life);
}
