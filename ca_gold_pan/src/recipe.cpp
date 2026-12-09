/** @file
 * @brief Initial-state recipes: `gc` graphs that make the initial field of a run.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca_gold_pan/recipe.hpp"

#include "gc_app/node_registry.hpp"
#include "gc_app/type_registry.hpp"

#include "gc_types/image.hpp"

#include "gc/computation_context.hpp"
#include "gc/computation_node.hpp"
#include "gc/computation_node_registry.hpp"
#include "gc/graph_computation.hpp"
#include "gc/yaml/parse_graph.hpp"

#include <yaml-cpp/yaml.h>

#include <algorithm>
#include <format>
#include <stdexcept>
#include <string>


namespace ca_gold_pan {

namespace {

auto make_context() -> gc::ComputationContext
{
    auto result = gc::ComputationContext{
        .type_registry = gc::type_registry(),
        .node_registry = gc::computation_node_registry()
    };
    gc_app::populate_node_registry(result.node_registry);
    gc_app::populate_type_registry(result.type_registry);
    return result;
}

[[noreturn]] auto fail(std::string_view message) -> void
{
    throw std::invalid_argument(std::format("Initial-state recipe: {}", message));
}

} // anonymous namespace


struct Recipe::Impl final
{
    gc::Computation computation;
    size_t seed_input{};
    size_t size_input{};
    size_t state_count_input{};
    gc::NodeIndex output_node{};
    gc::OutputPort output_port{};
};

Recipe::Recipe(std::string_view text) :
    impl_{std::make_unique<Impl>()}
{
    auto doc = YAML::Load(std::string{text});
    if (!doc.IsMap() || !doc["graph"])
        fail("no 'graph' section");

    auto context = make_context();
    auto [g, inputs, node_map, input_names] =
        gc::yaml::parse_graph(doc["graph"], context);

    auto find_input =
        [&](std::string_view name, const mpk::mix::value::Type* type,
            std::string_view type_name) -> size_t
    {
        auto it = std::ranges::find(input_names, name);
        if (it == input_names.end())
            fail(std::format(
                "no graph input '{}' (the runner sets inputs seed, size "
                "and state_count)", name));
        auto index = static_cast<size_t>(it - input_names.begin());
        if (inputs.values.at(index).type() != type)
            fail(std::format("graph input '{}' must have type {}", name, type_name));
        return index;
    };
    impl_->seed_input =
        find_input("seed", mpk::mix::value::type_of<uint64_t>(), "U64");
    impl_->size_input =
        find_input("size", mpk::mix::value::type_of<gc_types::UintSize>(), "UintSize");
    impl_->state_count_input =
        find_input("state_count", mpk::mix::value::type_of<uint8_t>(), "U8");

    auto node_it = node_map.find("initial_state");
    if (node_it == node_map.end())
        fail("no node named 'initial_state'");
    auto node_pos = std::ranges::find_if(
        g.nodes, [&](const auto& node) { return node.get() == node_it->second; });
    impl_->output_node =
        gc::NodeIndex{static_cast<uint32_t>(node_pos - g.nodes.begin())};
    auto output_names = node_it->second->output_names();
    auto port_pos = std::ranges::find(output_names, std::string_view{"image"});
    if (port_pos == output_names.end())
        fail("node 'initial_state' has no output 'image'");
    impl_->output_port =
        gc::OutputPort{static_cast<uint8_t>(port_pos - output_names.begin())};

    impl_->computation = gc::computation(std::move(g), inputs);
}

Recipe::~Recipe() = default;
Recipe::Recipe(Recipe&&) noexcept = default;
auto Recipe::operator=(Recipe&&) noexcept -> Recipe& = default;

auto Recipe::initial_state(ca::Size size, uint64_t seed, uint8_t state_count)
    -> std::vector<ca::State>
{
    auto& c = impl_->computation;
    auto& values = c.source_inputs.values;
    values[impl_->seed_input] = seed;
    values[impl_->size_input] = gc_types::UintSize{size.width, size.height};
    values[impl_->state_count_input] = state_count;
    gc::compute(c);

    auto node_outputs = group(c.result.outputs, impl_->output_node);
    const auto& output = node_outputs[impl_->output_port];
    if (output.type() != mpk::mix::value::type_of<gc_types::I8Image>())
        fail("output 'initial_state.image' is not an I8Image");
    const auto& image = output.as<gc_types::I8Image>();
    if (image.size.width != size.width || image.size.height != size.height
        || image.data.size() != size.cell_count())
        fail(std::format(
            "the field is {}x{}, expected {}x{}",
            image.size.width, image.size.height, size.width, size.height));

    auto result = std::vector<ca::State>(image.data.size());
    std::ranges::transform(
        image.data, result.begin(),
        [](int8_t pixel) { return static_cast<ca::State>(pixel); });
    auto bad = std::ranges::find_if(
        result, [&](ca::State s) { return s >= state_count; });
    if (bad != result.end())
        fail(std::format(
            "the field contains state {}, but the rule has {} states "
            "(a clamp_states node can fit it)",
            *bad, state_count));
    return result;
}

} // namespace ca_gold_pan
