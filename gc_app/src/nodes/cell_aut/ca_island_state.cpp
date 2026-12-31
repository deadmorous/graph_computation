/** @file
 * @brief The `ca_island_state` node: an island on a uniform background as the initial
 * state of a cellular automaton (`ca::init_islands`).
 *
 * Inputs: `island` (string: an island code such as `B0:2x2:10/21`, or empty),
 * `seed` (U64), `size` (`UintSize`), `state_count` (U8). Output: `image`
 * (`I8Image`, cells hold states `0 .. state_count-1`).
 *
 * With an empty `island` the seed is the island's ordinal in the enumeration
 * of the state count (`ca::init_islands::enumerate`), so a recipe with this
 * node gives the island of each slot of an island stage. The island is placed
 * by `ca::init_islands::place`: its box centred on the background.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "gc_app/nodes/cell_aut/ca_island_state.hpp"

#include "gc_types/image.hpp"

#include "gc/computation_node.hpp"
#include "gc/expect_n_node_args.hpp"
#include "gc/node_port_names.hpp"

#include "ca/init_islands.hpp"

#include "mpk/mix/func_ref/func_ref.hpp"

#include <cassert>
#include <algorithm>
#include <format>
#include <map>
#include <mutex>
#include <stdexcept>
#include <string>
#include <vector>


using namespace std::string_view_literals;
using namespace gc::literals;

namespace gc_app::cell_aut {

using namespace gc_types;

namespace {

// Islands of the enumeration beyond this ordinal are refused: enumerating them
// would take long, and no island stage has that many slots.
constexpr uint64_t max_ordinal = 10'000'000;

// The island of an ordinal. The enumeration of each state count is cached and
// extended (at least doubled) when a larger ordinal is asked for: the runs of
// an island stage ask for every ordinal in turn.
auto island_of_ordinal(uint8_t state_count, uint64_t ordinal) -> ca::init_islands::Island
{
    static auto mutex = std::mutex{};
    static auto cache = std::map<uint8_t, std::vector<ca::init_islands::Island>>{};
    auto lock = std::lock_guard{mutex};
    auto& islands = cache[state_count];
    if (ordinal >= islands.size())
    {
        auto count = std::min(std::max(ordinal + 1, 2 * uint64_t{islands.size()}),
                              max_ordinal);
        islands = ca::init_islands::enumerate(state_count, count).islands;
    }
    return islands.at(ordinal);
}

} // anonymous namespace

class CaIslandState final :
    public gc::ComputationNode
{
public:
    auto input_names() const
        -> gc::InputNames override
    {
        return gc::node_input_names<CaIslandState>(
            "island"sv, "seed"sv, "size"sv, "state_count"sv);
    }

    auto output_names() const
        -> gc::OutputNames override
    { return gc::node_output_names<CaIslandState>("image"sv); }

    auto default_inputs(gc::InputValues result) const
        -> void override
    {
        assert(result.size() == 4_gc_ic);
        result[0_gc_i] = std::string{};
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
        namespace ii = ca::init_islands;
        assert(inputs.size() == 4_gc_ic);
        assert(result.size() == 1_gc_oc);
        const auto& code = inputs[0_gc_i].as<std::string>();
        auto seed = inputs[1_gc_i].convert_to<uint64_t>();
        const auto& size = inputs[2_gc_i].as<UintSize>();
        auto state_count = inputs[3_gc_i].convert_to<uint8_t>();

        if (size.width < 1 || size.height < 1)
            throw std::invalid_argument(
                "ca_island_state: width and height must be positive");
        if (state_count < 2)
            throw std::invalid_argument(
                "ca_island_state: islands need at least 2 states");

        auto island = ii::Island{};
        if (code.empty())
        {
            if (seed >= max_ordinal)
                throw std::invalid_argument(std::format(
                    "ca_island_state: the ordinal {} is not below {}", seed, max_ordinal));
            island = island_of_ordinal(state_count, seed);
        }
        else
            island = ii::parse_island_code(code, state_count);

        auto cells = ii::place(island, state_count, ca::Size{size.width, size.height});
        result[0_gc_o] = I8Image{
            .size = size,
            .data = std::vector<int8_t>(cells.begin(), cells.end())
        };

        if (progress)
            progress(1);

        return true;
    }
};

auto make_ca_island_state(
        mpk::mix::value::ConstValueSpan args, const gc::ComputationContext&)
    -> std::shared_ptr<gc::ComputationNode>
{
    gc::expect_no_node_args("CaIslandState", args);
    return std::make_shared<CaIslandState>();
}

} // namespace gc_app::cell_aut
