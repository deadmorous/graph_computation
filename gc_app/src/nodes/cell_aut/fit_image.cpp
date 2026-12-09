/** @file
 * @brief The `fit_image` node: an image centered on a background of a given size.
 *
 * Inputs: `input_image` (`I8Image`), `size` (`UintSize`), `background` (I8).
 * Output: `image` (`I8Image`) of the given size, with the input image
 * centered in it: cropped where it is larger, and surrounded by `background`
 * where it is smaller. So a hand-made image can be the initial state of a
 * field of any size.
 *
 * Centering: the input's column `x` goes to output column
 * `x + (out_width - in_width) / 2` (division rounded toward negative
 * infinity), and likewise for rows.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "gc_app/nodes/cell_aut/fit_image.hpp"

#include "gc_types/image.hpp"

#include "gc/computation_node.hpp"
#include "gc/expect_n_node_args.hpp"
#include "gc/node_port_names.hpp"

#include "mpk/mix/func_ref/func_ref.hpp"

#include <cassert>
#include <cstdint>
#include <stdexcept>


using namespace std::string_view_literals;
using namespace gc::literals;

namespace gc_app::cell_aut {

using namespace gc_types;

namespace {

/// `(out - in) / 2`, rounded toward negative infinity.
auto center_offset(uint32_t out, uint32_t in) -> int64_t
{
    auto d = int64_t{out} - int64_t{in};
    return d >= 0 ? d / 2 : -((-d + 1) / 2);
}

} // anonymous namespace

class FitImage final :
    public gc::ComputationNode
{
public:
    auto input_names() const
        -> gc::InputNames override
    {
        return gc::node_input_names<FitImage>(
            "input_image"sv, "size"sv, "background"sv);
    }

    auto output_names() const
        -> gc::OutputNames override
    { return gc::node_output_names<FitImage>("image"sv); }

    auto default_inputs(gc::InputValues result) const
        -> void override
    {
        assert(result.size() == 3_gc_ic);
        result[0_gc_i] = I8Image{.size = {1, 1}, .data = {0}};
        result[1_gc_i] = UintSize{64, 64};
        result[2_gc_i] = int8_t{};
    }

    auto compute_outputs(
            gc::OutputValues result,
            gc::ConstInputValues inputs,
            const std::stop_token&,
            const gc::NodeProgress& progress) const
        -> bool override
    {
        assert(inputs.size() == 3_gc_ic);
        assert(result.size() == 1_gc_oc);
        const auto& in = inputs[0_gc_i].as<I8Image>();
        const auto& size = inputs[1_gc_i].as<UintSize>();
        auto background = inputs[2_gc_i].convert_to<int8_t>();

        if (in.data.size() != size_t{in.size.width} * in.size.height)
            throw std::invalid_argument(
                "fit_image: input image data doesn't match its size");

        auto out = I8Image{
            .size = size,
            .data = std::vector<int8_t>(
                size_t{size.width} * size.height, background)
        };
        auto ox = center_offset(size.width, in.size.width);
        auto oy = center_offset(size.height, in.size.height);
        for (uint32_t y=0; y<size.height; ++y)
        {
            auto iy = int64_t{y} - oy;
            if (iy < 0 || iy >= int64_t{in.size.height})
                continue;
            for (uint32_t x=0; x<size.width; ++x)
            {
                auto ix = int64_t{x} - ox;
                if (ix < 0 || ix >= int64_t{in.size.width})
                    continue;
                out.data[size_t{y} * size.width + x] =
                    in.data[static_cast<size_t>(iy) * in.size.width + ix];
            }
        }
        result[0_gc_o] = std::move(out);

        if (progress)
            progress(1);

        return true;
    }
};

auto make_fit_image(
        mpk::mix::value::ConstValueSpan args, const gc::ComputationContext&)
    -> std::shared_ptr<gc::ComputationNode>
{
    gc::expect_no_node_args("FitImage", args);
    return std::make_shared<FitImage>();
}

} // namespace gc_app::cell_aut
