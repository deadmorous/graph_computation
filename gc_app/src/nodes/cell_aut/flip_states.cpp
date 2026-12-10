/** @file
 * @brief The `flip_states` node: cell states flipped, v -> state_count-1-v.
 *
 * Inputs: `input_image` (`I8Image`), `state_count` (U8). Output: `image`
 * (`I8Image`), where every cell state `v` becomes `state_count - 1 - v`.
 * This is the state flip of `ca::flip()`: the flipped twin of a sum rule,
 * run from the flipped initial state, gives the flipped evolution. States
 * outside `0 .. state_count-1` are an error (clamp them first).
 *
 * Cells hold states `0 .. 255` stored in `int8_t`, as in the `cell2d` node:
 * a negative pixel value `v` means state `v + 256`.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "gc_app/nodes/cell_aut/flip_states.hpp"

#include "gc_types/image.hpp"

#include "gc/computation_node.hpp"
#include "gc/expect_n_node_args.hpp"
#include "gc/node_port_names.hpp"

#include "mpk/mix/func_ref/func_ref.hpp"

#include <cassert>
#include <cstdint>
#include <format>
#include <stdexcept>


using namespace std::string_view_literals;
using namespace gc::literals;

namespace gc_app::cell_aut {

using namespace gc_types;

class FlipStates final :
    public gc::ComputationNode
{
public:
    auto input_names() const
        -> gc::InputNames override
    {
        return gc::node_input_names<FlipStates>(
            "input_image"sv, "state_count"sv);
    }

    auto output_names() const
        -> gc::OutputNames override
    { return gc::node_output_names<FlipStates>("image"sv); }

    auto default_inputs(gc::InputValues result) const
        -> void override
    {
        assert(result.size() == 2_gc_ic);
        result[0_gc_i] = I8Image{.size = {1, 1}, .data = {0}};
        result[1_gc_i] = uint8_t{2};
    }

    auto compute_outputs(
            gc::OutputValues result,
            gc::ConstInputValues inputs,
            const std::stop_token&,
            const gc::NodeProgress& progress) const
        -> bool override
    {
        assert(inputs.size() == 2_gc_ic);
        assert(result.size() == 1_gc_oc);
        const auto& in = inputs[0_gc_i].as<I8Image>();
        auto state_count = inputs[1_gc_i].convert_to<uint8_t>();

        if (state_count == 0)
            throw std::invalid_argument(
                "flip_states: state_count must be positive");

        auto max_state = static_cast<uint8_t>(state_count - 1);
        auto out = I8Image{.size = in.size, .data = in.data};
        for (auto& pixel : out.data)
        {
            auto state = static_cast<uint8_t>(pixel);
            if (state > max_state)
                throw std::invalid_argument(std::format(
                    "flip_states: state {} is not below the state count {}",
                    int{state}, int{state_count}));
            pixel = static_cast<int8_t>(max_state - state);
        }
        result[0_gc_o] = std::move(out);

        if (progress)
            progress(1);

        return true;
    }
};

auto make_flip_states(
        mpk::mix::value::ConstValueSpan args, const gc::ComputationContext&)
    -> std::shared_ptr<gc::ComputationNode>
{
    gc::expect_no_node_args("FlipStates", args);
    return std::make_shared<FlipStates>();
}

} // namespace gc_app::cell_aut
