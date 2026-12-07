/** @file
 * @brief Field geometry.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "ca/host_device.hpp"

#include <cstddef>
#include <cstdint>


namespace ca {

/// How the field boundary is treated.
enum class Topology : uint8_t
{
    /// Opposite edges are glued together; every cell has 8 neighbors.
    Torus,

    /// Cells at edges and corners have fewer neighbors and use separate maps
    /// (`SumRule::map6`, `SumRule::map4`).
    Rect
};

/// Cell state, `0 .. state_count-1`.
using State = uint8_t;

/// Field size in cells. Cells are stored row by row, one `State` per cell.
struct Size final
{
    uint32_t width{};
    uint32_t height{};

    auto operator==(const Size&) const noexcept -> bool = default;

    CA_HOST_DEVICE auto cell_count() const noexcept -> size_t
    { return size_t{width} * height; }
};

} // namespace ca
