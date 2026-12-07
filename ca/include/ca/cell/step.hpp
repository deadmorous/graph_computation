/** @file
 * @brief Per-cell stepping functions shared by the CPU and CUDA backends.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "ca/field.hpp"
#include "ca/host_device.hpp"


/// Functions in `ca::cell` compute one cell (or one small piece) of a step or
/// of a metric. They are the code shared by the CPU loops and the CUDA
/// kernels, so both produce identical results: plain types, no allocation,
/// no exceptions, no range checks (callers validate their inputs first).
namespace ca::cell {

/// Sum over the Moore neighborhood of cell `x` in row `c`, with `p` and `n`
/// the rows above and below and `xl`, `xr` the columns left and right of `x`
/// (on a torus, wrapped by the caller). Includes the cell itself if
/// `CountSelf`.
template <bool CountSelf, typename Index>
CA_HOST_DEVICE inline auto neighborhood_sum(
    const State* p, const State* c, const State* n,
    Index xl, Index x, Index xr) noexcept -> int
{
    int sum =
        p[xl] + p[x] + p[xr] +
        c[xl] +        c[xr] +
        n[xl] + n[x] + n[xr];
    if constexpr (CountSelf)
        sum += c[x];
    return sum;
}

} // namespace ca::cell
