/** @file
 * @brief Per-cell metric functions shared by the CPU and CUDA backends.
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


namespace ca::cell {

// ---- Global cycle

/// The term of cell `index` with state `state` in the frame hash. The frame
/// hash is the sum of all terms modulo 2^64, so it can be computed as
/// a parallel reduction.
CA_HOST_DEVICE constexpr auto frame_hash_term(uint64_t index, State state) noexcept
    -> uint64_t
{
    return mix64((index << 8 | state) + 0x9e3779b97f4a7c15ull);
}

/// Detects the first repetition of a frame hash within `MaxPeriod` frames.
/// Plain data: lives in device memory on the GPU, updated by one thread.
struct CycleDetector final
{
    static constexpr uint32_t MaxPeriod = 64;

    uint64_t hashes[MaxPeriod];     // frame t at t % MaxPeriod
    uint32_t period;                // 0: no cycle found yet
    int64_t start;                  // -1: no cycle found yet

    CA_HOST_DEVICE auto reset(uint64_t hash0) noexcept -> void
    {
        for (auto& h : hashes)
            h = 0;
        hashes[0] = hash0;
        period = 0;
        start = -1;
    }

    /// Records the hash of frame `t` >= 1.
    CA_HOST_DEVICE auto observe(uint32_t t, uint64_t hash) noexcept -> void
    {
        if (period != 0)
            return;
        auto max_period = t < MaxPeriod ? t : MaxPeriod;
        for (uint32_t p=1; p<=max_period; ++p)
            if (hashes[(t - p) % MaxPeriod] == hash)
            {
                period = p;
                start = static_cast<int64_t>(t) - p;
                return;
            }
        hashes[t % MaxPeriod] = hash;
    }
};


// ---- Periods

inline constexpr uint32_t MaxLag = 8;
inline constexpr uint32_t MinRepeat = 8;

/// Updates the count of consecutive steps with equal state at some lag:
/// increments (saturating at 255) if `same`, resets otherwise. Branchless,
/// so CPU loops vectorize.
CA_HOST_DEVICE constexpr auto update_repeat(uint8_t repeat, bool same) noexcept
    -> uint8_t
{
    return static_cast<uint8_t>((repeat + (repeat != 255)) * same);
}

/// The period of a cell from its repeat counts at lags 1..MaxLag, found at
/// `repeats[0]`, `repeats[stride]`, ...: the smallest lag p whose count is at
/// least `max(2p, MinRepeat)`, or 0 if there is none.
CA_HOST_DEVICE constexpr auto cell_period(const uint8_t* repeats, size_t stride) noexcept
    -> uint32_t
{
    for (uint32_t p=1; p<=MaxLag; ++p)
    {
        auto need = 2*p > MinRepeat ? 2*p : MinRepeat;
        if (repeats[(p - 1) * stride] >= need)
            return p;
    }
    return 0;
}


// ---- Context entropy

inline constexpr uint32_t MaxContextBins = 1u << 17;

/// Number of context bins for `state_count` states: one per context
/// (W, NW, N, NE) if all (context, state) pairs fit into MaxContextBins,
/// otherwise contexts are hashed into fewer bins.
CA_HOST_DEVICE constexpr auto context_bin_count(uint32_t state_count) noexcept
    -> uint32_t
{
    auto k = uint64_t{state_count};
    return k*k*k*k*k <= MaxContextBins
        ? static_cast<uint32_t>(k*k*k*k)
        : MaxContextBins / state_count;
}

/// The context bin of a cell with neighbors W, NW, N, NE.
CA_HOST_DEVICE constexpr auto context_bin(
    State w, State nw, State n, State ne,
    uint32_t state_count, uint32_t bin_count) noexcept -> uint32_t
{
    auto k = state_count;
    auto context = ((uint32_t{w} * k + nw) * k + n) * k + ne;
    return uint64_t{k}*k*k*k == bin_count
        ? context
        : static_cast<uint32_t>(mix64(context) % bin_count);
}

/// The state of a 2x2 block (cells in the order top-left, top-right,
/// bottom-left, bottom-right): the most common one, and on ties the tied
/// state of the earliest cell. Commutes with relabeling states.
CA_HOST_DEVICE constexpr auto block_majority(State a, State b, State c, State d) noexcept
    -> State
{
    State cells[4] = {a, b, c, d};
    auto best = a;
    auto best_count = 0;
    for (auto s : cells)
    {
        auto count = (s == a) + (s == b) + (s == c) + (s == d);
        if (count > best_count)     // strictly: the earlier cell wins ties
        {
            best = s;
            best_count = count;
        }
    }
    return best;
}

// ---- Damage spreading

/// The `j`-th perturbation of the twin run in damage spreading: the cell
/// index, and the offset (1 .. state_count-1) added to its state modulo
/// state_count. Cells may repeat; each perturbation is applied in order.
struct Damage final
{
    uint64_t index;
    uint32_t offset;
};

CA_HOST_DEVICE constexpr auto damage(
    uint64_t seed, uint32_t j, uint64_t cell_count, uint32_t state_count) noexcept
    -> Damage
{
    auto bits = counter_random(seed, RngStream::Damage, 2 * uint64_t{j});
    // cell_count may exceed 32 bits in principle; use the high bits.
    auto index = static_cast<uint64_t>(
        (static_cast<unsigned __int128>(bits) * cell_count) >> 64);
    auto offset = 1 + uniform_below(
        counter_random(seed, RngStream::Damage, 2 * uint64_t{j} + 1),
        state_count - 1);
    return {index, offset};
}

/// Number of perturbed cells: one per 256 cells, at least one.
CA_HOST_DEVICE constexpr auto damage_count(uint64_t cell_count) noexcept -> uint32_t
{
    auto n = cell_count / 256;
    return n == 0 ? 1 : static_cast<uint32_t>(n);
}


// ---- Euler number

/// The bit-quad class of a 2x2 block (top-left a, top-right b, bottom-left c,
/// bottom-right d) for the mask of cells in state `s`: 1 or 3 if that many
/// cells are in `s`, 2 if two diagonal cells are, 0 otherwise. Gray's
/// formula gives the Euler number of the mask with 8-connectivity from the
/// numbers of quads in these classes: (n1 - n3 - 2*n2) / 4.
CA_HOST_DEVICE constexpr auto quad_class(State a, State b, State c, State d, State s) noexcept
    -> uint32_t
{
    auto n = (a == s) + (b == s) + (c == s) + (d == s);
    if (n == 1 || n == 3)
        return static_cast<uint32_t>(n);
    if (n == 2 && (a == s) == (d == s))
        return 2;
    return 0;
}

} // namespace ca::cell
