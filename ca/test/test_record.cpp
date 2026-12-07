/** @file
 * @brief Tests for ca::Record.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/record.hpp"

#include <gtest/gtest.h>

#include <limits>


TEST(Ca_Record, SetFindMerge)
{
    auto r = ca::Record{};
    r.set("a", int64_t{1});
    r.set("b", 0.5);
    r.set("a", int64_t{2});
    ASSERT_EQ(r.columns().size(), 2);
    EXPECT_EQ(std::get<int64_t>(*r.find("a")), 2);
    EXPECT_EQ(r.find("c"), nullptr);

    auto other = ca::Record{};
    other.set("c", std::string{"x"});
    other.set("b", 1.5);
    r.merge(other);
    ASSERT_EQ(r.columns().size(), 3);
    EXPECT_EQ(std::get<double>(*r.find("b")), 1.5);
}

TEST(Ca_Record, Json)
{
    auto r = ca::Record{};
    r.set("i", int64_t{-3});
    r.set("d", 0.1);
    r.set("s", std::string{"a\"b\\c\n"});
    r.set("v", std::vector<double>{1, 0.25, std::numeric_limits<double>::infinity()});
    EXPECT_EQ(
        ca::to_json(r),
        R"({"i":-3,"d":0.1,"s":"a\"b\\c\n","v":[1,0.25,null]})");
    EXPECT_EQ(ca::to_json({}), "{}");
}
