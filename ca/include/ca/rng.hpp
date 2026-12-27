/** @file
 * @brief Counter-based random numbers.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "ca/host_device.hpp"

#include <cstdint>


namespace ca {

/// Independent random streams for different purposes, so that e.g. the
/// initial state and the damage pattern of a run don't share numbers.
enum class RngStream : uint64_t
{
    InitialState = 1,
    Damage = 2,
    RuleSample = 3,
    RuleAnalysis = 4
};

/// The SplitMix64 finalizer: a bijective mix of 64 bits.
CA_HOST_DEVICE constexpr auto mix64(uint64_t x) noexcept -> uint64_t
{
    x = (x ^ (x >> 30)) * 0xbf58476d1ce4e5b9ull;
    x = (x ^ (x >> 27)) * 0x94d049bb133111ebull;
    return x ^ (x >> 31);
}

/// Random 64 bits for item `counter` of stream `stream` under `seed`.
///
/// There is no generator state: each number is a hash of its coordinates.
/// The result therefore doesn't depend on the order in which numbers are
/// requested, on threads, or on CPU vs. GPU. For fixed `seed` and `stream`,
/// different counters give different numbers.
CA_HOST_DEVICE constexpr auto counter_random(
    uint64_t seed, RngStream stream, uint64_t counter) noexcept -> uint64_t
{
    constexpr uint64_t golden_gamma = 0x9e3779b97f4a7c15ull;
    auto key = mix64(mix64(seed + golden_gamma) ^ static_cast<uint64_t>(stream));
    return mix64(key + (counter + 1) * golden_gamma);
}

/// Maps random 64 bits to `[0, bound)`. Integer-only (multiply-shift on the
/// high 32 bits); the bias is below `bound / 2^32`.
CA_HOST_DEVICE constexpr auto uniform_below(uint64_t bits, uint32_t bound) noexcept
    -> uint32_t
{
    return static_cast<uint32_t>(((bits >> 32) * bound) >> 32);
}

} // namespace ca
