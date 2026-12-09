/** @file
 * @brief The `clamp_states` node: cell states clamped to a state count.
 *
 * Inputs: `input_image` (`I8Image`), `state_count` (U8). Output: `image`
 * (`I8Image`), where every cell state above `state_count - 1` becomes
 * `state_count - 1`. So an image made for more states (e.g. a hand-drawn
 * picture) fits an automaton with fewer.
 *
 * Cells hold states `0 .. 255` stored in `int8_t`, as in the `cell2d` node:
 * a negative pixel value `v` means state `v + 256`.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "gc_app/nodes/cell_aut/clamp_states.hpp"

#include "gc_types/image.hpp"

#include "gc/computation_node.hpp"
#include "gc/expect_n_node_args.hpp"
#include "gc/node_port_names.hpp"

#include "mpk/mix/func_ref/func_ref.hpp"

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <stdexcept>


using namespace std::string_view_literals;
using namespace gc::literals;

namespace gc_app::cell_aut {

using namespace gc_types;

class ClampStates final :
    public gc::ComputationNode
{
public:
    auto input_names() const
        -> gc::InputNames override
    {
        return gc::node_input_names<ClampStates>(
            "input_image"sv, "state_count"sv);
    }

    auto output_names() const
        -> gc::OutputNames override
    { return gc::node_output_names<ClampStates>("image"sv); }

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
                "clamp_states: state_count must be positive");

        auto max_state = static_cast<uint8_t>(state_count - 1);
        auto out = I8Image{.size = in.size, .data = in.data};
        for (auto& pixel : out.data)
        {
            auto state = static_cast<uint8_t>(pixel);
            pixel = static_cast<int8_t>(std::min(state, max_state));
        }
        result[0_gc_o] = std::move(out);

        if (progress)
            progress(1);

        return true;
    }
};

auto make_clamp_states(
        mpk::mix::value::ConstValueSpan args, const gc::ComputationContext&)
    -> std::shared_ptr<gc::ComputationNode>
{
    gc::expect_no_node_args("ClampStates", args);
    return std::make_shared<ClampStates>();
}

} // namespace gc_app::cell_aut
