/** @file
 * @brief Tests for Cell2dRules conversions.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "gc_app/nodes/cell_aut/cell2d.hpp"
#include "gc_app/types/cell2d_rules.hpp"

#include "gc_types/image.hpp"

#include "ca/step.hpp"

#include "gc/computation_context.hpp"
#include "gc/computation_node.hpp"

#include "mpk/mix/func_ref/func_ref.hpp"

#include <gtest/gtest.h>

#include <random>


using namespace gc_app;
using namespace gc_types;

namespace {

constexpr int8_t NC = -128;
constexpr ca::State CaNC = ca::NoChange;

using CaMap = std::vector<ca::State>;

} // anonymous namespace


TEST(GcApp_Cell2dRules, ToCaRule)
{
    // Zero-based rules are copied as is, except for NoChange
    auto rules = Cell2dRules{};
    auto rule = to_ca_rule(rules);
    EXPECT_EQ(rule.state_count, rules.state_count);
    EXPECT_EQ(rule.count_self, rules.count_self);
    EXPECT_EQ(rule.map9, (CaMap{0, 0, CaNC, 1, 0, 0, 0, 0, 0}));
    EXPECT_TRUE(rule.map6.empty());
    EXPECT_TRUE(rule.map4.empty());
    EXPECT_EQ(ca_topology(rules), ca::Topology::Torus);

    // Not counting self: the original map is indexed by sum - 9*min_state,
    // while the sum covers 8 cells, so the shifted map starts at index 1.
    rules = Cell2dRules{
        .state_count = 2,
        .min_state = -1,
        .tor = true,
        .count_self = false,
        .map9 = {NC, -1, 0, NC, -1, 0, 0, -1, NC, 0},
        .map6 = {},
        .map4 = {}
    };
    rule = to_ca_rule(rules);
    EXPECT_EQ(rule.map9, (CaMap{0, 1, CaNC, 0, 1, 1, 0, CaNC, 1}));

    // Counting self: indices are unchanged.
    rules.count_self = true;
    rule = to_ca_rule(rules);
    EXPECT_EQ(rule.map9, (CaMap{CaNC, 0, 1, CaNC, 0, 1, 1, 0, CaNC, 1}));

    // Rectangle: map6 and map4 are converted as well.
    rules.tor = false;
    rules.map6 = {0, -1, NC, 0, 0, 0, -1};
    rules.map4 = {-1, NC, 0, 0, -1};
    rule = to_ca_rule(rules);
    EXPECT_EQ(ca_topology(rules), ca::Topology::Rect);
    EXPECT_EQ(rule.map6, (CaMap{1, 0, CaNC, 1, 1, 1, 0}));
    EXPECT_EQ(rule.map4, (CaMap{0, CaNC, 1, 1, 0}));

    // Reachable entries missing in the original map
    rules.map4.pop_back();
    EXPECT_THROW(to_ca_rule(rules), std::invalid_argument);

    // Values out of range
    rules.map4.push_back(1);
    EXPECT_THROW(to_ca_rule(rules), std::invalid_argument);
    rules.map4.back() = -2;
    EXPECT_THROW(to_ca_rule(rules), std::invalid_argument);
    rules.map4.back() = 0;
    EXPECT_NO_THROW(to_ca_rule(rules));

    // 255 states only fit into int8_t with min_state = -127
    rules = Cell2dRules{
        .state_count = 255,
        .min_state = -127,
        .tor = true,
        .count_self = true,
        .map9 = std::vector<int8_t>(254*9+1, 127),
        .map6 = {},
        .map4 = {}
    };
    rules.map9[0] = -127;
    rule = to_ca_rule(rules);
    EXPECT_EQ(rule.map9.front(), 0);
    EXPECT_EQ(rule.map9.back(), 254);
}

TEST(GcApp_Cell2dRules, ToCaRuleMatchesMinStateStepping)
{
    // The node with min_state != 0 (stepped by its own code, not by the ca
    // library) evolves the field as ca::step evolves the zero-based field
    // under to_ca_rule(rules).
    auto node = cell_aut::make_cell2d({}, {});
    auto rng = std::mt19937{42};

    for (bool tor : {true, false})
        for (bool count_self : {false, true})
            for (auto [k, m] : {std::pair{4, -2}, {255, -127}})
            {
                auto dist = std::uniform_int_distribution<int>(0, k);
                auto map = [&](int n)
                {
                    auto result = std::vector<int8_t>((k-1)*n + 1);
                    for (auto& v : result)
                    {
                        auto x = dist(rng);
                        v = x == k ? NC : static_cast<int8_t>(x + m);
                    }
                    return result;
                };
                auto rules = Cell2dRules{
                    .state_count = static_cast<uint8_t>(k),
                    .min_state = static_cast<int8_t>(m),
                    .tor = tor,
                    .count_self = count_self,
                    .map9 = map(9),
                    .map6 = map(6),
                    .map4 = map(4)
                };

                auto size = ca::Size{20, 15};
                auto state_dist = std::uniform_int_distribution<int>(0, k-1);
                auto cells = std::vector<ca::State>(size.cell_count());
                for (auto& v : cells)
                    v = static_cast<ca::State>(state_dist(rng));

                auto image = I8Image{
                    .size = {size.width, size.height},
                    .data = std::vector<int8_t>(cells.size())
                };
                for (size_t i=0; i<cells.size(); ++i)
                    image.data[i] = static_cast<int8_t>(cells[i] + m);

                auto rule = to_ca_rule(rules);
                auto topology = ca_topology(rules);
                for (int step=0; step<5; ++step)
                {
                    mpk::mix::value::ValueVec inputs(2);
                    mpk::mix::value::ValueVec outputs(1);
                    inputs[0] = rules;
                    inputs[1] = image;
                    node->compute_outputs(outputs, inputs, {}, {});
                    image = outputs[0].as<I8Image>();

                    auto next = std::vector<ca::State>(cells.size());
                    ca::step(next, cells, size, rule, topology);
                    cells = next;

                    for (size_t i=0; i<cells.size(); ++i)
                        ASSERT_EQ(image.data[i], cells[i] + m)
                            << "tor " << tor << ", count_self " << count_self
                            << ", states " << k << ", step " << step
                            << ", cell " << i;
                }
            }
}

TEST(GcApp_Cell2dRules, Cell2dNodeToleratesStatesBelowMinState)
{
    // With min_state != 0, cells below min_state are summed as signed
    // numbers, as long as the sums stay within the maps. Examples rely on
    // that: a 255-state rule with min_state -127 on an image loaded from a
    // 256-color PNG with an offset of -127, where palette index 255 becomes
    // -128.
    auto node = cell_aut::make_cell2d({}, {});
    auto rules = Cell2dRules{
        .state_count = 255,
        .min_state = -127,
        .tor = true,
        .count_self = false,
        .map9 = std::vector<int8_t>(254*9+1, NC),
        .map6 = {},
        .map4 = {}
    };
    auto image = I8Image{
        .size = {3, 3},
        .data = std::vector<int8_t>(9, -128)
    };
    mpk::mix::value::ValueVec inputs(2);
    mpk::mix::value::ValueVec outputs(1);
    inputs[0] = rules;
    inputs[1] = image;
    ASSERT_NO_THROW(node->compute_outputs(outputs, inputs, {}, {}));
    EXPECT_EQ(outputs[0].as<I8Image>().data, image.data);
}
