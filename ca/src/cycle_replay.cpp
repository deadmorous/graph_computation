/** @file
 * @brief Replaying the frames of a run once it is in a cycle.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/cycle_replay.hpp"

#include <algorithm>
#include <cassert>
#include <cstring>


namespace ca {

CycleReplay::CycleReplay(size_t cell_count, bool enabled) :
    cells_{cell_count}
{
    if (!enabled || cell_count == 0)
        return;
    // a cycle of period p needs p frames (the frame closing it is compared, not kept)
    max_period_ = static_cast<uint32_t>(
        std::min(size_t{MaxPeriod}, MaxBytes / (cell_count * sizeof(State))));
}

auto CycleReplay::slot(uint32_t k) noexcept -> std::span<State>
{ return std::span{frames_}.subspan(k * cells_, cells_); }

auto CycleReplay::slot(uint32_t k) const noexcept -> std::span<const State>
{ return std::span{frames_}.subspan(k * cells_, cells_); }

auto CycleReplay::start(std::span<const State> frame0) -> void
{
    period_ = found_at_ = probe_ = 0;
    if (max_period_ == 0)
        return;
    frames_.resize(size_t{max_period_} * cells_);
    std::ranges::copy(frame0, slot(0).begin());
}

auto CycleReplay::add(uint32_t t, std::span<const State> frame) -> bool
{
    if (max_period_ == 0 || found())
        return found();
    assert(t > probe_ && frame.size() == cells_);
    auto k = t - probe_;
    if (std::memcmp(frame.data(), slot(0).data(), cells_ * sizeof(State)) == 0)
    {
        period_ = k;
        found_at_ = t;
        return true;
    }
    if (k < max_period_)
        std::ranges::copy(frame, slot(k).begin());
    else
    {
        // No repetition of the probe within max_period_ steps: probe again.
        probe_ = t;
        std::ranges::copy(frame, slot(0).begin());
    }
    return false;
}

auto CycleReplay::frame(uint32_t s) const noexcept -> std::span<const State>
{
    assert(found() && s >= probe_);
    // Frames probe_ .. found_at_ - 1 are in slots 0 .. period_ - 1, and
    // frame found_at_ + i equals frame probe_ + i mod period_.
    auto k = s < found_at_ ? s - probe_ : (s - found_at_) % period_;
    return slot(k);
}

} // namespace ca
