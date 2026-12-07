/** @file
 * @brief Tests for rule codes.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/rule_code.hpp"

#include <gtest/gtest.h>


TEST(Ca_RuleCode, Life)
{
    auto life = ca::SumRule{
        .state_count = 2,
        .count_self = false,
        .map9 = {0, 0, ca::NoChange, 1, 0, 0, 0, 0, 0}
    };
    EXPECT_EQ(ca::rule_code(life), "2n:00-100000");
    EXPECT_EQ(ca::parse_rule_code("2n:00-100000"), life);

    // Unreachable entries are not encoded
    life.map9.push_back(1);
    EXPECT_EQ(ca::rule_code(life), "2n:00-100000");
}

TEST(Ca_RuleCode, RoundTrip)
{
    for (auto code : {
            "1n:0",
            "1s:-",
            "2s:0-11-0010-",
            "3s:0-21--0120012-00120",
            "11n:0,1,2,3,4,5,6,7,8,9,10,-,0,0,0,0,0,0,0,0,0,0,0,0,0,0"
                ",0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0"
                ",0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0"})
    {
        EXPECT_EQ(ca::rule_code(ca::parse_rule_code(code)), code);
    }
}

TEST(Ca_RuleCode, Errors)
{
    for (auto code : {
            "", "2:0", "2x:000000000", "0n:", "256n:0", "2n:00-10000",
            "2n:00-1000000", "2n:00-100002", "2n:00-10000a", "a2n:00-100000",
            "11n:0,1"})
    {
        EXPECT_THROW(ca::parse_rule_code(code), std::invalid_argument) << code;
    }
}
