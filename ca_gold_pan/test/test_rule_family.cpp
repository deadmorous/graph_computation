/** @file
 * @brief Tests of the rule families, including golden values.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca_gold_pan/rule_family.hpp"

#include "ca/rule_code.hpp"

#include <gtest/gtest.h>

#include <set>


using namespace ca_gold_pan;

TEST(CaGoldPan_RuleFamily, Names)
{
    EXPECT_EQ(family_name(RuleFamily::Sum9Enum), "sum9-enum/v1");
    EXPECT_EQ(family_name(RuleFamily::Sum9Uniform), "sum9-uniform/v1");
    EXPECT_EQ(parse_family("sum9-enum/v1"), RuleFamily::Sum9Enum);
    EXPECT_EQ(parse_family("sum9-uniform/v1"), RuleFamily::Sum9Uniform);
    EXPECT_THROW(parse_family("sum9-uniform"), std::invalid_argument);
}

TEST(CaGoldPan_RuleFamily, EnumSpace)
{
    EXPECT_EQ(enum_space_size(2, false), 19683u);           // 3^9
    EXPECT_EQ(enum_space_size(2, true), 59049u);            // 3^10
    EXPECT_EQ(enum_space_size(3, false), 17179869184u);     // 4^17
    EXPECT_EQ(enum_space_size(4, false), 298023223876953125u);  // 5^25
    EXPECT_FALSE(enum_space_size(4, true));                 // 5^28 > 2^64
    EXPECT_FALSE(enum_space_size(10, false));
    EXPECT_THROW(enum_rule(4, true, 0), std::invalid_argument);
    EXPECT_THROW(enum_rule(2, false, 19683), std::invalid_argument);
}

TEST(CaGoldPan_RuleFamily, EnumRoundTrip)
{
    for (uint64_t i : { 0ull, 1ull, 2ull, 3ull, 1234ull, 19682ull })
        EXPECT_EQ(enum_index(enum_rule(2, false, i)), i);
    for (uint64_t i : { 0ull, 987654321ull, 17179869183ull })
        EXPECT_EQ(enum_index(enum_rule(3, false, i)), i);
    EXPECT_EQ(enum_index(enum_rule(4, false, 298023223876953124u)), 298023223876953124u);

    // Entry 0 is the least significant digit; digit N is NoChange.
    EXPECT_EQ(ca::rule_code(enum_rule(2, false, 0)), "2n:000000000");
    EXPECT_EQ(ca::rule_code(enum_rule(2, false, 1)), "2n:100000000");
    EXPECT_EQ(ca::rule_code(enum_rule(2, false, 2)), "2n:-00000000");
    EXPECT_EQ(ca::rule_code(enum_rule(2, false, 3)), "2n:010000000");
    EXPECT_EQ(ca::rule_code(enum_rule(2, false, 19682)), "2n:---------");

    auto life = ca::parse_rule_code("2n:00-100000");
    EXPECT_EQ(ca::rule_code(enum_rule(2, false, enum_index(life))), "2n:00-100000");
}

TEST(CaGoldPan_RuleFamily, EnumCanonicalCoversAllTwins)
{
    // Every 2n rule is a canonical rule or the twin of one in the list.
    auto all = family_rules(RuleFamily::Sum9Enum, 2, false, 0, 19682, true);
    auto codes = std::set<std::string>{};
    for (const auto& r : all)
    {
        EXPECT_FALSE(r.flipped);
        EXPECT_FALSE(ca::canonical(r.rule).flipped);
        codes.insert(ca::rule_code(r.rule));
        codes.insert(ca::rule_code(ca::flip(r.rule)));
    }
    EXPECT_EQ(codes.size(), 19683u);
    EXPECT_GT(all.size(), 19683u / 2);
    EXPECT_LT(all.size(), 19683u / 2 + 200);

    EXPECT_EQ(family_rules(RuleFamily::Sum9Enum, 2, false, 0, 19682, false).size(), 19683u);
    EXPECT_THROW(family_rules(RuleFamily::Sum9Enum, 2, false, 0, 19683, true),
                 std::invalid_argument);
    EXPECT_THROW(family_rules(RuleFamily::Sum9Enum, 2, false, 5, 4, true),
                 std::invalid_argument);
}

TEST(CaGoldPan_RuleFamily, Uniform)
{
    // Deterministic, all values used, NoChange about as often as each state.
    EXPECT_EQ(uniform_rule(3, false, 42), uniform_rule(3, false, 42));
    EXPECT_NE(uniform_rule(3, false, 42), uniform_rule(3, false, 43));
    auto counts = std::vector<size_t>(4, 0);
    for (uint64_t i=0; i<1000; ++i)
        for (auto v : uniform_rule(3, false, i).map9)
            ++counts[v == ca::NoChange ? 3 : v];
    for (auto c : counts)
        EXPECT_NEAR(static_cast<double>(c) / 17000, 0.25, 0.02);

    auto rules = family_rules(RuleFamily::Sum9Uniform, 3, false, 100, 199, true);
    ASSERT_EQ(rules.size(), 100u);
    auto flipped = 0;
    for (size_t k=0; k<rules.size(); ++k)
    {
        auto drawn = uniform_rule(3, false, 100 + k);
        EXPECT_EQ(rules[k].index, 100 + k);
        EXPECT_EQ(rules[k].rule, ca::canonical(drawn).rule);
        EXPECT_EQ(rules[k].flipped, ca::canonical(drawn).flipped);
        flipped += rules[k].flipped;
    }
    EXPECT_GT(flipped, 30);
    EXPECT_LT(flipped, 70);
    auto raw = family_rules(RuleFamily::Sum9Uniform, 3, false, 100, 100, false);
    EXPECT_EQ(raw.at(0).rule, uniform_rule(3, false, 100));

    // Different (N, count_self) give unrelated sequences, also for large N.
    EXPECT_EQ(uniform_rule(10, true, 0).map9.size(), 82u);
}

// Golden values: what a (family, N, count_self, index) means is frozen.
// If this test fails, the family's definition changed: restore it, or make
// a new version of the family (e.g. sum9-uniform/v2) with its own values.
TEST(CaGoldPan_RuleFamily, GoldenValues)
{
    auto code = [](RuleFamily f, uint8_t n, bool cs, uint64_t i, bool canonical)
    { return ca::rule_code(family_rules(f, n, cs, i, i, canonical).at(0).rule); };
    auto uniform = [&](uint8_t n, bool cs, uint64_t i)
    { return code(RuleFamily::Sum9Uniform, n, cs, i, false); };

    // sum9-uniform/v1, as drawn
    EXPECT_EQ(uniform(2, false, 0), "2n:011001101");
    EXPECT_EQ(uniform(2, false, 1), "2n:1-11-0111");
    EXPECT_EQ(uniform(2, false, 2), "2n:0-100-101");
    EXPECT_EQ(uniform(2, true, 0), "2s:0001000-1-");
    EXPECT_EQ(uniform(3, false, 0), "3n:-21-111021012-111");
    EXPECT_EQ(uniform(3, false, 1), "3n:0120--2-22212-101");
    EXPECT_EQ(uniform(3, false, 2), "3n:-20102-2-0221-1--");
    EXPECT_EQ(uniform(3, true, 7), "3s:22-2002211-22112221");
    EXPECT_EQ(uniform(4, false, 1000000), "4n:1-33-3-0102-02--131133332");
    EXPECT_EQ(uniform(5, false, 0), "5n:41201442400-13341044321-340332-0-");
    EXPECT_EQ(uniform(10, false, 0),
              "10n:37654907-1-762-17-10-5819559--2628370-21837169707468973--4939302-408-741-");

    // sum9-uniform/v1, canonical
    EXPECT_EQ(code(RuleFamily::Sum9Uniform, 2, false, 0, true), "2n:010011001");
    EXPECT_EQ(code(RuleFamily::Sum9Uniform, 3, false, 0, true), "3n:111-012102111-10-");
    EXPECT_EQ(code(RuleFamily::Sum9Uniform, 3, true, 7, true), "3s:10001100-1100220-00");

    // sum9-enum/v1
    EXPECT_EQ(code(RuleFamily::Sum9Enum, 3, false, 987654321, false), "3n:10-202212-1-22-00");
    EXPECT_EQ(code(RuleFamily::Sum9Enum, 2, false, 1234, false),
              ca::rule_code(enum_rule(2, false, 1234)));
    EXPECT_EQ(enum_index(ca::parse_rule_code("2n:00-100000")), 45u);  // 2*9 + 1*27
}
