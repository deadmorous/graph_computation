/** @file
 * @brief Per-cell initial state, shared by the CPU and CUDA backends.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "ca/field.hpp"
#include "ca/host_device.hpp"
#include "ca/rng.hpp"

#include <cstdint>


namespace ca {

/// Where the random cells of an initial state are.
enum class InitRegion : uint8_t
{
    /// The whole field.
    Whole,

    /// Cells with `dx² + dy² <= radius²`, where `(dx, dy)` is the offset
    /// from the center cell `(width/2, height/2)`.
    Disk,

    /// Cells with `|dx| <= radius` and `|dy| <= radius`, i.e. a square of side
    /// `2*radius + 1` around the center cell.
    Square
};

} // namespace ca


namespace ca::cell {

/// An initial state in plain form, pointing to the weights instead of owning
/// them (see `ca::InitSpec` for the meaning of the fields). `weight_total` is
/// the sum of the weights and must be positive.
struct InitParams final
{
    InitRegion region;
    uint32_t radius;
    State outer_state;
    const uint32_t* weights;
    uint32_t weight_count;
    uint32_t weight_total;
};

/// Whether offset `(dx, dy)` from the center is in the region.
CA_HOST_DEVICE inline auto in_region(
    InitRegion region, uint32_t radius, int64_t dx, int64_t dy) noexcept -> bool
{
    auto r = static_cast<int64_t>(radius);
    switch (region)
    {
        case InitRegion::Whole:
            return true;
        case InitRegion::Disk:
            return dx*dx + dy*dy <= r*r;
        case InitRegion::Square:
            return dx <= r && -dx <= r && dy <= r && -dy <= r;
    }
    return false;
}

/// The initial state of cell `(x, y)` of a field of the given size.
/// Depends only on the parameters, the seed and the cell's index.
CA_HOST_DEVICE inline auto initial_state(
    const InitParams& params, uint64_t seed, Size size,
    uint32_t x, uint32_t y) noexcept -> State
{
    auto dx = int64_t{x} - int64_t{size.width / 2};
    auto dy = int64_t{y} - int64_t{size.height / 2};
    if (!in_region(params.region, params.radius, dx, dy))
        return params.outer_state;

    auto index = uint64_t{y} * size.width + x;
    auto u = uniform_below(
        counter_random(seed, RngStream::InitialState, index),
        params.weight_total);
    auto state = State{};
    for (uint32_t i=0; i<params.weight_count; ++i, ++state)
    {
        if (u < params.weights[i])
            break;
        u -= params.weights[i];
    }
    return state;
}

} // namespace ca::cell
