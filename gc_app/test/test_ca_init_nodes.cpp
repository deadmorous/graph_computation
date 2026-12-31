/** @file
 * @brief Tests of the nodes making initial states from recipes:
 * `ca_initial_state`, `ca_island_state`, `fit_image`, `clamp_states`, `flip_states`.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "gc_app/nodes/cell_aut/ca_initial_state.hpp"
#include "gc_app/nodes/cell_aut/ca_island_state.hpp"
#include "gc_app/nodes/cell_aut/clamp_states.hpp"
#include "gc_app/nodes/cell_aut/flip_states.hpp"
#include "gc_app/nodes/cell_aut/fit_image.hpp"
#include "gc_app/node_registry.hpp"
#include "gc_app/type_registry.hpp"
#include "gc_app/types/ca_init_spec.hpp"

#include "gc_types/image.hpp"

#include "gc/computation_context.hpp"
#include "gc/computation_node.hpp"
#include "gc/computation_node_registry.hpp"
#include "gc/graph_computation.hpp"
#include "gc/yaml/parse_graph.hpp"

#include "ca/init_islands.hpp"
#include "ca/initial_state.hpp"

#include "common/compiler_diagnostic.hpp"

#include "mpk/mix/func_ref/func_ref.hpp"

#include <yaml-cpp/yaml.h>

#include <gtest/gtest.h>

#include <span>


using namespace gc_app;
using namespace gc_types;
using namespace gc::literals;
using namespace std::literals;

namespace {

auto expected_cells(
    const ca::InitSpec& spec, ca::Size size, uint64_t seed) -> std::vector<int8_t>
{
    auto cells = std::vector<ca::State>(size.cell_count());
    ca::generate_initial_state(cells, size, spec, seed);
    return {cells.begin(), cells.end()};
}

} // anonymous namespace


TEST(GcApp_Node, CaInitialState)
{
    auto node = cell_aut::make_ca_initial_state({}, {});
    ASSERT_EQ(node->input_count(), 4_gc_ic);
    ASSERT_EQ(node->output_count(), 1_gc_oc);
    EXPECT_EQ(node->input_names()[0_gc_i], "spec"sv);
    EXPECT_EQ(node->input_names()[1_gc_i], "seed"sv);
    EXPECT_EQ(node->input_names()[2_gc_i], "size"sv);
    EXPECT_EQ(node->input_names()[3_gc_i], "state_count"sv);
    EXPECT_EQ(node->output_names()[0_gc_o], "image"sv);

    auto inputs = mpk::mix::value::ValueVec(4);
    auto outputs = mpk::mix::value::ValueVec(1);
    node->default_inputs(inputs);

    // Uniform weights over 3 states (empty weights), on a 20x10 field.
    inputs[0] = CaInitSpec{.region = "disk", .radius = 4, .outer_state = 1};
    inputs[1] = uint64_t{42};
    inputs[2] = UintSize{20, 10};
    inputs[3] = uint8_t{3};
    node->compute_outputs(outputs, inputs, {}, {});

    const auto& image = outputs[0].as<I8Image>();
    EXPECT_EQ(image.size, UintSize(20, 10));
    auto spec = ca::InitSpec{
        .region = ca::InitRegion::Disk,
        .radius = 4,
        .outer_state = 1,
        .weights = {1, 1, 1}};
    EXPECT_EQ(image.data, expected_cells(spec, {20, 10}, 42));

    // Invalid for the state count: outer state 1 with a single state.
    inputs[3] = uint8_t{1};
    EXPECT_THROW(node->compute_outputs(outputs, inputs, {}, {}),
                 std::invalid_argument);

    // Unknown region.
    inputs[0] = CaInitSpec{.region = "circle"};
    inputs[3] = uint8_t{2};
    EXPECT_THROW(node->compute_outputs(outputs, inputs, {}, {}),
                 std::invalid_argument);
}

TEST(GcApp_Node, CaIslandState)
{
    namespace ii = ca::init_islands;
    auto node = cell_aut::make_ca_island_state({}, {});
    ASSERT_EQ(node->input_count(), 4_gc_ic);
    ASSERT_EQ(node->output_count(), 1_gc_oc);
    EXPECT_EQ(node->input_names()[0_gc_i], "island"sv);
    EXPECT_EQ(node->input_names()[1_gc_i], "seed"sv);
    EXPECT_EQ(node->input_names()[2_gc_i], "size"sv);
    EXPECT_EQ(node->input_names()[3_gc_i], "state_count"sv);
    EXPECT_EQ(node->output_names()[0_gc_o], "image"sv);

    auto inputs = mpk::mix::value::ValueVec(4);
    auto outputs = mpk::mix::value::ValueVec(1);
    node->default_inputs(inputs);
    auto expected = [](const ii::Island& island, uint8_t n, ca::Size size) {
        auto cells = ii::place(island, n, size);
        return std::vector<int8_t>(cells.begin(), cells.end());
    };

    // By ordinal (empty code): the islands of the enumeration, in any order of
    // ordinals (the cache grows).
    auto islands = ii::enumerate(3, 300).islands;
    inputs[2] = UintSize{21, 12};
    inputs[3] = uint8_t{3};
    for (auto ordinal : {uint64_t{5}, uint64_t{0}, uint64_t{299}, uint64_t{77}})
    {
        inputs[1] = ordinal;
        node->compute_outputs(outputs, inputs, {}, {});
        EXPECT_EQ(outputs[0].as<I8Image>().size, UintSize(21, 12));
        EXPECT_EQ(outputs[0].as<I8Image>().data,
                  expected(islands[ordinal], 3, {21, 12})) << ordinal;
    }

    // By code: the seed is ignored.
    inputs[0] = std::string{"B2:2x2:10/21"};
    inputs[1] = uint64_t{12345};
    node->compute_outputs(outputs, inputs, {}, {});
    EXPECT_EQ(outputs[0].as<I8Image>().data,
              expected(ii::parse_island_code("B2:2x2:10/21", 3), 3, {21, 12}));

    // A malformed code, a box larger than the field, a single state.
    inputs[0] = std::string{"B0:2x2:1"};
    EXPECT_THROW(node->compute_outputs(outputs, inputs, {}, {}), std::invalid_argument);
    inputs[0] = std::string{"B0:2x2:10/21"};
    inputs[2] = UintSize{1, 12};
    EXPECT_THROW(node->compute_outputs(outputs, inputs, {}, {}), std::invalid_argument);
    inputs[2] = UintSize{21, 12};
    inputs[3] = uint8_t{1};
    EXPECT_THROW(node->compute_outputs(outputs, inputs, {}, {}), std::invalid_argument);
}

TEST(GcApp_Node, FitImage)
{
    auto node = cell_aut::make_fit_image({}, {});
    ASSERT_EQ(node->input_count(), 3_gc_ic);
    EXPECT_EQ(node->input_names()[0_gc_i], "input_image"sv);
    EXPECT_EQ(node->input_names()[1_gc_i], "size"sv);
    EXPECT_EQ(node->input_names()[2_gc_i], "background"sv);
    EXPECT_EQ(node->output_names()[0_gc_o], "image"sv);

    auto inputs = mpk::mix::value::ValueVec(3);
    auto outputs = mpk::mix::value::ValueVec(1);
    node->default_inputs(inputs);

    // 2x2 image padded to 4x3: column offset 1, row offset 0.
    inputs[0] = I8Image{.size = {2, 2}, .data = {1, 2, 3, 4}};
    inputs[1] = UintSize{4, 3};
    inputs[2] = int8_t{9};
    node->compute_outputs(outputs, inputs, {}, {});
    EXPECT_EQ(outputs[0].as<I8Image>().size, UintSize(4, 3));
    EXPECT_EQ(outputs[0].as<I8Image>().data,
              (std::vector<int8_t>{
                  9, 1, 2, 9,
                  9, 3, 4, 9,
                  9, 9, 9, 9}));

    // 3x3 image cropped to 1x2: column offset -1, row offset -1 (rounded down).
    inputs[0] = I8Image{.size = {3, 3}, .data = {1, 2, 3, 4, 5, 6, 7, 8, 9}};
    inputs[1] = UintSize{1, 2};
    node->compute_outputs(outputs, inputs, {}, {});
    EXPECT_EQ(outputs[0].as<I8Image>().data, (std::vector<int8_t>{5, 8}));
}

TEST(GcApp_Node, ClampStates)
{
    auto node = cell_aut::make_clamp_states({}, {});
    ASSERT_EQ(node->input_count(), 2_gc_ic);
    EXPECT_EQ(node->input_names()[0_gc_i], "input_image"sv);
    EXPECT_EQ(node->input_names()[1_gc_i], "state_count"sv);

    auto inputs = mpk::mix::value::ValueVec(2);
    auto outputs = mpk::mix::value::ValueVec(1);
    node->default_inputs(inputs);

    // -1 is state 255.
    inputs[0] = I8Image{.size = {4, 1}, .data = {0, 2, 5, -1}};
    inputs[1] = uint8_t{3};
    node->compute_outputs(outputs, inputs, {}, {});
    EXPECT_EQ(outputs[0].as<I8Image>().data, (std::vector<int8_t>{0, 2, 2, 2}));

    inputs[1] = uint8_t{0};
    EXPECT_THROW(node->compute_outputs(outputs, inputs, {}, {}),
                 std::invalid_argument);
}

TEST(GcApp_Node, FlipStates)
{
    auto node = cell_aut::make_flip_states({}, {});
    ASSERT_EQ(node->input_count(), 2_gc_ic);

    auto inputs = mpk::mix::value::ValueVec(2);
    auto outputs = mpk::mix::value::ValueVec(1);
    node->default_inputs(inputs);

    inputs[0] = I8Image{.size = {4, 1}, .data = {0, 1, 2, 0}};
    inputs[1] = uint8_t{3};
    node->compute_outputs(outputs, inputs, {}, {});
    EXPECT_EQ(outputs[0].as<I8Image>().data, (std::vector<int8_t>{2, 1, 0, 2}));

    // State 254 of 255 states is stored as -2; it flips to 0, and 0 to 254.
    inputs[0] = I8Image{.size = {2, 1}, .data = {-2, 0}};
    inputs[1] = uint8_t{255};
    node->compute_outputs(outputs, inputs, {}, {});
    EXPECT_EQ(outputs[0].as<I8Image>().data, (std::vector<int8_t>{0, -2}));

    inputs[0] = I8Image{.size = {1, 1}, .data = {3}};
    inputs[1] = uint8_t{3};
    EXPECT_THROW(node->compute_outputs(outputs, inputs, {}, {}),
                 std::invalid_argument);
}

TEST(GcApp, InitialStateRecipeGraph)
{
    // A recipe as in ca_gold_pan: inputs seed, size, state_count set by the
    // runner, the result in node `initial_state`.
    constexpr auto* config_text = R"(
nodes:
  - name: generate
    type: ca_initial_state
  - name: initial_state
    type: clamp_states
edges:
  - [generate.image, initial_state.input_image]
inputs:
  - name: spec
    type: CaInitSpec
    value:
      region: square
      radius: 2
      outer_state: 0
      weights: [1, 1, 1, 1]
    destinations: [generate.spec]
  - name: seed
    type: U64
    value: 7
    destinations: [generate.seed]
  - name: size
    type: UintSize
    value: {width: 16, height: 12}
    destinations: [generate.size]
  - name: state_count
    type: U8
    value: 4
    destinations: [generate.state_count, initial_state.state_count]
)";

    auto context = gc::ComputationContext{
        .type_registry = gc::type_registry(),
        .node_registry = gc::computation_node_registry()
    };
    populate_node_registry(context.node_registry);
    populate_type_registry(context.type_registry);

    auto [g, inputs, node_map, input_names] =
        gc::yaml::parse_graph(YAML::Load(config_text), context);
    auto c = gc::computation(g, inputs);
    gc::compute(c);

    GCLIB_DIAGNOSTIC_PUSH();
    GCLIB_DISABLE_DANGLING_REFERENCE();
    const auto& image = group(c.result.outputs, 1_gc_n)[0_gc_o].as<I8Image>();
    GCLIB_DIAGNOSTIC_POP();

    auto spec = ca::InitSpec{
        .region = ca::InitRegion::Square,
        .radius = 2,
        .outer_state = 0,
        .weights = {1, 1, 1, 1}};
    EXPECT_EQ(image.size, UintSize(16, 12));
    EXPECT_EQ(image.data, expected_cells(spec, {16, 12}, 7));
}
