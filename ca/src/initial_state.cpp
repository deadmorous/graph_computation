/** @file
 * @brief Deterministic initial states.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/initial_state.hpp"

#include "ca/rng.hpp"

#include <cstdlib>
#include <format>
#include <limits>
#include <stdexcept>


namespace ca {

auto validate(const InitSpec& spec, uint8_t state_count) -> void
{
    if (spec.weights.size() > state_count)
        throw std::invalid_argument(std::format(
            "InitSpec: {} weights for {} states",
            spec.weights.size(), int{state_count}));

    auto total = uint64_t{};
    for (auto w : spec.weights)
        total += w;
    if (total == 0)
        throw std::invalid_argument("InitSpec: all weights are zero");
    if (total > std::numeric_limits<uint32_t>::max())
        throw std::invalid_argument(std::format(
            "InitSpec: sum of weights {} doesn't fit into 32 bits", total));

    if (spec.outer_state >= state_count)
        throw std::invalid_argument(std::format(
            "InitSpec: outer_state {} is not a state of {}",
            int{spec.outer_state}, int{state_count}));
}

auto generate_initial_state(
    std::span<State> field,
    Size size,
    const InitSpec& spec,
    uint64_t seed) -> void
{
    if (field.size() != size.cell_count())
        throw std::invalid_argument(std::format(
            "generate_initial_state: field {}x{} needs {} cells, got {}",
            size.width, size.height, size.cell_count(), field.size()));

    // The state count is only needed for validation; weights define the
    // random states, outer_state the rest.
    validate(spec, 255);

    auto total = uint32_t{};
    for (auto w : spec.weights)
        total += w;

    auto random_state = [&](uint64_t index) -> State
    {
        auto u = uniform_below(
            counter_random(seed, RngStream::InitialState, index), total);
        auto state = State{};
        for (auto w : spec.weights)
        {
            if (u < w)
                break;
            u -= w;
            ++state;
        }
        return state;
    };

    auto in_region = [&](long dx, long dy)
    {
        auto r = static_cast<long>(spec.radius);
        switch (spec.region)
        {
            case InitRegion::Whole:
                return true;
            case InitRegion::Disk:
                return dx*dx + dy*dy <= r*r;
            case InitRegion::Square:
                return std::labs(dx) <= r && std::labs(dy) <= r;
        }
        return false;
    };

    auto xc = static_cast<long>(size.width / 2);
    auto yc = static_cast<long>(size.height / 2);
    auto index = uint64_t{};
    for (uint32_t y=0; y<size.height; ++y)
        for (uint32_t x=0; x<size.width; ++x, ++index)
            field[index] = in_region(x - xc, y - yc)
                ? random_state(index)
                : spec.outer_state;
}

} // namespace ca
