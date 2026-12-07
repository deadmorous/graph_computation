/** @file
 * @brief Deterministic initial states.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/initial_state.hpp"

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

auto init_params(const InitSpec& spec) -> cell::InitParams
{
    auto total = uint32_t{};
    for (auto w : spec.weights)
        total += w;
    return {
        .region = spec.region,
        .radius = spec.radius,
        .outer_state = spec.outer_state,
        .weights = spec.weights.data(),
        .weight_count = static_cast<uint32_t>(spec.weights.size()),
        .weight_total = total
    };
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

    auto params = init_params(spec);
    auto index = size_t{};
    for (uint32_t y=0; y<size.height; ++y)
        for (uint32_t x=0; x<size.width; ++x)
            field[index++] = cell::initial_state(params, seed, size, x, y);
}

} // namespace ca
