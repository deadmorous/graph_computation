/** @file
 * @brief Tests for ca::SumRule.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/sum_rule.hpp"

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
