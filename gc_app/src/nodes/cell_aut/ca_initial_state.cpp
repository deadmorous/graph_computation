/** @file
 * @brief The `ca_initial_state` node: a deterministic initial state of a cellular automaton.
 *
 * Inputs: `spec` (`CaInitSpec`), `seed` (U64), `size` (`UintSize`),
 * `state_count` (U8). Output: `image` (`I8Image`, cells hold states
 * `0 .. state_count-1`).
 *
 * The image is made by `ca::generate_initial_state()`, the function the
 * `ca` library's runs use, so the same inputs give the same cells as a run
 * with that initial state and seed.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "gc_app/nodes/cell_aut/ca_initial_state.hpp"

#include "gc_app/types/ca_init_spec.hpp"

#include "gc_types/image.hpp"

#include "gc/computation_node.hpp"
#include "gc/expect_n_node_args.hpp"
#include "gc/node_port_names.hpp"

#include "mpk/mix/func_ref/func_ref.hpp"

#include <cassert>
#include <span>
#include <stdexcept>


using namespace std::string_view_literals;
using namespace gc::literals;

namespace gc_app::cell_aut {

using namespace gc_types;

class CaInitialState final :
    public gc::ComputationNode
{
public:
    auto input_names() const
        -> gc::InputNames override
    {
        return gc::node_input_names<CaInitialState>(
            "spec"sv, "seed"sv, "size"sv, "state_count"sv);
    }

    auto output_names() const
        -> gc::OutputNames override
    { return gc::node_output_names<CaInitialState>("image"sv); }

    auto default_inputs(gc::InputValues result) const
        -> void override
    {
        assert(result.size() == 4_gc_ic);
        result[0_gc_i] = CaInitSpec{};
        result[1_gc_i] = uint64_t{};
        result[2_gc_i] = UintSize{64, 64};
        result[3_gc_i] = uint8_t{2};
    }

    auto compute_outputs(
            gc::OutputValues result,
            gc::ConstInputValues inputs,
            const std::stop_token&,
            const gc::NodeProgress& progress) const
        -> bool override
    {
        assert(inputs.size() == 4_gc_ic);
        assert(result.size() == 1_gc_oc);
        const auto& spec = inputs[0_gc_i].as<CaInitSpec>();
        auto seed = inputs[1_gc_i].convert_to<uint64_t>();
        const auto& size = inputs[2_gc_i].as<UintSize>();
        auto state_count = inputs[3_gc_i].convert_to<uint8_t>();

        if (size.width < 1 || size.height < 1)
            throw std::invalid_argument(
                "ca_initial_state: width and height must be positive");

        auto ca_spec = to_ca_init_spec(spec, state_count);
        auto image = I8Image{
            .size = size,
            .data = std::vector<int8_t>(size.width * size.height)
        };
        auto cells = std::span{
            reinterpret_cast<ca::State*>(image.data.data()), image.data.size()};
        ca::generate_initial_state(
            cells, ca::Size{size.width, size.height}, ca_spec, seed);
        result[0_gc_o] = std::move(image);

        if (progress)
            progress(1);

        return true;
    }
};

auto make_ca_initial_state(
        mpk::mix::value::ConstValueSpan args, const gc::ComputationContext&)
    -> std::shared_ptr<gc::ComputationNode>
{
    gc::expect_no_node_args("CaInitialState", args);
    return std::make_shared<CaInitialState>();
}

} // namespace gc_app::cell_aut
