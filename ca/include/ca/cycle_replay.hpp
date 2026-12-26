/** @file
 * @brief Replaying the frames of a run once it is in a cycle.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "ca/field.hpp"

#include <cstdint>
#include <span>
#include <vector>


namespace ca {

/// Detects that a run's frames have entered a cycle and then gives the
/// remaining frames without stepping (vibes/000011, milestone 2).
///
/// A run is deterministic, so once frame t equals frame t - p, every later
/// frame s is frame t - p + (s - t) mod p. Detection compares each new frame
/// with a probe frame (byte by byte, no hashes) for at most `max_period()`
/// steps, then moves the probe to the current frame. The frames since the
/// probe are kept, so when frame t equals the probe, the frames of the whole
/// cycle are at hand. A cycle of period p starting at frame c is found by
/// frame c + max_period() + p at the latest; the period found is the
/// smallest one if the probe is in the cycle.
///
/// Frames replayed are bit for bit those stepping would give, so metrics fed
/// with them produce identical records.
class CycleReplay final
{
public:
    /// Periods up to 64, fewer when the frames of a cycle would exceed
    /// `MaxBytes`; for fields above `MaxBytes` cells no detection.
    static constexpr uint32_t MaxPeriod = 64;
    static constexpr size_t MaxBytes = size_t{64} << 20;

    /// `enabled == false`: never finds a cycle (and keeps no frames).
    explicit CycleReplay(size_t cell_count, bool enabled = true);

    /// The longest period detected, 0 if detection is off.
    auto max_period() const noexcept -> uint32_t
    { return max_period_; }

    /// Starts with frame 0.
    auto start(std::span<const State> frame0) -> void;

    /// Takes frame `t` (t = 1, 2, ... in order) of the stepped run; returns
    /// true when the run is found to be in a cycle (then `found()` holds and
    /// frames are no longer taken).
    auto add(uint32_t t, std::span<const State> frame) -> bool;

    auto found() const noexcept -> bool
    { return period_ != 0; }

    /// The cycle's period, 0 if no cycle was found.
    auto period() const noexcept -> uint32_t
    { return period_; }

    /// The frame at which the cycle was found (it equals frame
    /// `found_at() - period()`), 0 if none was.
    auto found_at() const noexcept -> uint32_t
    { return found_at_; }

    /// Frame `s`, for s >= found_at() - period(); requires `found()`.
    auto frame(uint32_t s) const noexcept -> std::span<const State>;

private:
    auto slot(uint32_t k) noexcept -> std::span<State>;
    auto slot(uint32_t k) const noexcept -> std::span<const State>;

    size_t cells_{};
    uint32_t max_period_{};
    std::vector<State> frames_;     // frame probe_ + k in slot k, k < max_period_
    uint32_t probe_{};
    uint32_t period_{};
    uint32_t found_at_{};
};

} // namespace ca
