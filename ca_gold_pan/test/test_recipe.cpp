/** @file
 * @brief Tests of initial-state recipes.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca_gold_pan/recipe.hpp"

#include "ca/initial_state.hpp"

#include <gtest/gtest.h>

#include <filesystem>
#include <fstream>
#include <sstream>
#include <string>


namespace fs = std::filesystem;

namespace {

auto read_text(const fs::path& path) -> std::string
{
    auto in = std::ifstream{path};
    auto ss = std::stringstream{};
    ss << in.rdbuf();
    return ss.str();
}

auto preset(std::string_view name) -> std::string
{
    return read_text(
        fs::path{CA_GOLD_PAN_RECIPES_DIR} / (std::string{name} + ".gc"));
}

auto generated(const ca::InitSpec& spec, ca::Size size, uint64_t seed)
    -> std::vector<ca::State>
{
    auto result = std::vector<ca::State>(size.cell_count());
    ca::generate_initial_state(result, size, spec, seed);
    return result;
}

// A recipe with a given graph body appended to the runner's inputs.
auto recipe_text(std::string_view nodes_edges_inputs) -> std::string
{
    return std::string{"graph:\n"} + std::string{nodes_edges_inputs};
}

} // anonymous namespace


TEST(CaGoldPan_Recipe, Presets)
{
    struct Case final
    {
        std::string_view name;
        ca::InitSpec spec;
    };
    using enum ca::InitRegion;
    auto cases = {
        Case{"fill-uniform", {Whole, 0, 0, {1, 1, 1}}},
        Case{"fill-sparse", {Whole, 0, 0, {9, 1}}},
        Case{"pixel-1", {Square, 0, 0, {0, 1}}},
        Case{"pixel-0-on-1", {Square, 0, 1, {1}}},
        Case{"patch-5", {Square, 2, 0, {1, 1, 1}}},
        Case{"disk-16", {Disk, 16, 0, {1, 1, 1}}}};

    for (const auto& c : cases)
    {
        SCOPED_TRACE(c.name);
        auto recipe = ca_gold_pan::Recipe{preset(c.name)};
        // Several calls on one object: the runner's inputs change each time.
        for (auto [size, seed] : {std::pair{ca::Size{40, 30}, uint64_t{1}},
                                  std::pair{ca::Size{40, 30}, uint64_t{2}},
                                  std::pair{ca::Size{17, 64}, uint64_t{2}}})
        {
            EXPECT_EQ(recipe.initial_state(size, seed, 3),
                      generated(c.spec, size, seed));
        }
    }
}

TEST(CaGoldPan_Recipe, ContractErrors)
{
    constexpr auto* generate = R"(
  nodes:
    - name: initial_state
      type: ca_initial_state
  edges: []
  inputs:
    - name: seed
      type: U64
      value: 0
      destinations: [initial_state.seed]
    - name: size
      type: UintSize
      value: {width: 8, height: 8}
      destinations: [initial_state.size]
    - name: state_count
      type: U8
      value: 2
      destinations: [initial_state.state_count]
)";
    EXPECT_NO_THROW(ca_gold_pan::Recipe{recipe_text(generate)});

    // No graph section.
    EXPECT_THROW(ca_gold_pan::Recipe{"nodes: []"}, std::invalid_argument);

    // A missing runner input.
    auto text = recipe_text(generate);
    auto no_seed = text;
    no_seed.replace(no_seed.find("name: seed"), 10, "name: sead");
    EXPECT_THROW(ca_gold_pan::Recipe{no_seed}, std::invalid_argument);

    // A runner input of a wrong type.
    auto wrong_type = text;
    wrong_type.replace(wrong_type.find("type: U64"), 9, "type: U32");
    EXPECT_THROW(ca_gold_pan::Recipe{wrong_type}, std::invalid_argument);

    // No node named initial_state.
    auto no_node = text;
    auto rename = [&](std::string_view from, std::string_view to)
    {
        for (auto pos = no_node.find(from); pos != std::string::npos;
             pos = no_node.find(from))
            no_node.replace(pos, from.size(), to);
    };
    rename("name: initial_state", "name: generator");
    rename("initial_state.", "generator.");
    EXPECT_THROW(ca_gold_pan::Recipe{no_node}, std::invalid_argument);

    // A state not below state_count: weights for 3 states, the rule has 2.
    auto too_many_states = text;
    too_many_states += R"(    - name: spec
      type: CaInitSpec
      value: {region: whole, radius: 0, outer_state: 0, weights: [0, 0, 1]}
      destinations: [initial_state.spec]
)";
    auto recipe = ca_gold_pan::Recipe{too_many_states};
    EXPECT_THROW(recipe.initial_state({8, 8}, 1, 2), std::invalid_argument);
}

TEST(CaGoldPan_Recipe, FitAndClamp)
{
    // A 3-state pattern generated on a 5x5 field, fitted into a larger field
    // on a background of state 2, then clamped to 2 states.
    constexpr auto* text = R"(graph:
  nodes:
    - name: pattern
      type: ca_initial_state
    - name: fit
      type: fit_image
    - name: initial_state
      type: clamp_states
  edges:
    - [pattern.image, fit.input_image]
    - [fit.image, initial_state.input_image]
  inputs:
    - name: pattern_spec
      type: CaInitSpec
      value: {region: whole, radius: 0, outer_state: 0, weights: [1, 1, 1]}
      destinations: [pattern.spec]
    - name: pattern_size
      type: UintSize
      value: {width: 5, height: 5}
      destinations: [pattern.size]
    - name: pattern_states
      type: U8
      value: 3
      destinations: [pattern.state_count]
    - name: background
      type: I8
      value: 2
      destinations: [fit.background]
    - name: seed
      type: U64
      value: 0
      destinations: [pattern.seed]
    - name: size
      type: UintSize
      value: {width: 8, height: 8}
      destinations: [fit.size]
    - name: state_count
      type: U8
      value: 2
      destinations: [initial_state.state_count]
)";
    auto recipe = ca_gold_pan::Recipe{text};
    auto field = recipe.initial_state({9, 7}, 5, 2);

    auto pattern = generated({ca::InitRegion::Whole, 0, 0, {1, 1, 1}}, {5, 5}, 5);
    // Offsets: columns (9-5)/2 = 2, rows (7-5)/2 = 1.
    for (uint32_t y=0; y<7; ++y)
        for (uint32_t x=0; x<9; ++x)
        {
            auto inside = x >= 2 && x < 7 && y >= 1 && y < 6;
            auto expected = inside
                ? std::min<ca::State>(pattern[(y - 1) * 5 + (x - 2)], 1)
                : ca::State{1};
            EXPECT_EQ(field[y * 9 + x], expected) << x << ", " << y;
        }
}
