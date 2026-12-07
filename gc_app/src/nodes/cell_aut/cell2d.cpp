/** @file
 * @brief TODO: Brief docstring.
 *
 * TODO: More documentation here
 *
 * Copyright (C) 2025-2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve.mail.ru>
 */

#include "gc_app/nodes/cell_aut/cell2d.hpp"

#include "cell2d_min_state.hpp"

#include "gc_app/types/cell2d_rules.hpp"

#include "gc_types/image.hpp"

#include "ca/step.hpp"

#include "gc/expect_n_node_args.hpp"
#include "gc/computation_node.hpp"
#include "gc/node_port_names.hpp"

#include "mpk/mix/func_ref/func_ref.hpp"

#include <cassert>
#include <span>


using namespace std::string_view_literals;
using namespace gc::literals;

namespace gc_app::cell_aut {

using namespace gc_types;

class Cell2d final :
    public gc::ComputationNode
{
public:
    auto input_names() const
        -> gc::InputNames override
    { return gc::node_input_names<Cell2d>( "rules"sv, "input_state"sv ); }

    auto output_names() const
        -> gc::OutputNames override
    { return gc::node_output_names<Cell2d>( "output_state"sv ); }

    auto default_inputs(gc::InputValues result) const
        -> void override
    {
        assert(result.size() == 2_gc_ic);

        result[0_gc_i] = Cell2dRules{};

        constexpr Uint w = 100;
        constexpr Uint h = 100;
        result[1_gc_i] = I8Image
        {
            .size = {w, h},
            .data = std::vector<int8_t>(w*h, 0)
        };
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
        const auto& rules = inputs[0_gc_i].as<Cell2dRules>();
        const auto& in_image = inputs[1_gc_i].as<I8Image>();

        auto& out_image = [&]() -> I8Image&
        {
            static const auto* I8Image_type = mpk::mix::value::type_of<I8Image>();
            auto& out = result.front();
            if (out.type() == I8Image_type)
            {
                auto& image = out.as<I8Image>();
                if (image.size == in_image.size)
                    return image;
            }
            out = in_image;
            return out.as<I8Image>();
        }();

        advance(out_image, in_image, rules);

        if (progress)
            progress(1);
        return true;
    }

private:
    static auto advance(
        I8Image& out, const I8Image& in, const Cell2dRules& rules) -> void
    {
        if (rules.min_state != 0)
        {
            advance_with_min_state(out, in, rules);
            return;
        }

        // The ca library has states 0 .. state_count-1, stored as uint8_t.
        // With min_state == 0 they have the same bits as the image's int8_t.
        auto size = ca::Size{
            .width = in.size.width,
            .height = in.size.height
        };
        auto out_cells = std::span{
            reinterpret_cast<ca::State*>(out.data.data()), out.data.size()};
        auto in_cells = std::span{
            reinterpret_cast<const ca::State*>(in.data.data()), in.data.size()};
        ca::step(out_cells, in_cells, size, to_ca_rule(rules), ca_topology(rules));
    }
};

auto make_cell2d(mpk::mix::value::ConstValueSpan args, const gc::ComputationContext&)
    -> std::shared_ptr<gc::ComputationNode>
{
    gc::expect_no_node_args("Cell2d", args);
    return std::make_shared<Cell2d>();
}

} // namespace gc_app::cell_aut
