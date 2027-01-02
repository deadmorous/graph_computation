/** @file
 * @brief Islands as initial states: small patterns on a uniform background, their
 * enumeration up to the symmetries of the square, and exact pre-runs that tell what
 * an island grows into (vibe 000014, milestone A1; definitions in
 * ca_gold_pan/doc/init-islands.md).
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "ca/field.hpp"
#include "ca/sum_rule.hpp"

#include <cstdint>
#include <limits>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <vector>


namespace ca::init_islands {

/// An island: a pattern in a minimal bounding box on a uniform background.
///
/// Cells hold offsets from the background: offset k is the state
/// `(background + k) mod N`. The first and last row and column each hold a
/// cell with an offset other than 0. Cells are stored row by row.
struct Island final
{
    State background{};
    uint32_t width{};
    uint32_t height{};
    std::vector<State> offsets;

    auto operator==(const Island&) const noexcept -> bool = default;
};

/// The island code `B<background>:<width>x<height>:<rows>`: rows separated by
/// `/`, each row the offsets without separators, e.g. `B0:2x2:10/21`. With
/// more than 10 states every offset has the number of digits of N - 1,
/// zero-padded (`B3:2x1:0107` at 12 states).
auto island_code(const Island& island, uint8_t state_count) -> std::string;

/// Parses an island code; the digits per offset follow from the row length.
/// Throws `std::invalid_argument` on a malformed code, a box that is not
/// minimal, or a state or offset not below `state_count`.
auto parse_island_code(std::string_view code, uint8_t state_count) -> Island;

/// A field of the given size with background `island.background` and the
/// island's box at `((width - w) / 2, (height - h) / 2)`. Throws
/// `std::invalid_argument` if the box does not fit.
auto place(const Island& island, uint8_t state_count, Size size) -> std::vector<State>;

/// The island in its canonical form: of its views under the 8 symmetries of the
/// square those with `width >= height`, the one whose offsets (row by row) are
/// lexicographically smallest; the form the enumeration uses.
auto canonical(const Island& island) -> Island;


/// A bounding box, `width >= height` in the enumeration.
struct Box final
{
    uint32_t width{};
    uint32_t height{};

    auto operator==(const Box&) const noexcept -> bool = default;
};

/// The boxes in enumeration order: by area, then squarer first (smaller
/// width - height); `width >= height`.
auto box_after(Box box) -> Box;

struct Enumeration final
{
    /// The islands; an island's index is its ordinal.
    std::vector<Island> islands;

    /// The last box whose islands are all in `islands`, {0, 0} if none.
    Box last_complete_box;
};

/// The first islands of N states in the enumeration order, at most `budget`,
/// and none past box `last_box` if given (boxes in the order of `box_after()`).
///
/// Order: by box; within a box by the count of cells other than the background,
/// then patterns invariant under more symmetries of the box first, then by the
/// offsets (row by row, lexicographically); the background innermost. Each
/// pattern appears once up to the symmetries of the square, in its
/// lexicographically smallest form with `width >= height`. The order depends on
/// N alone, so ordinals do not depend on the budget or the box limit.
auto enumerate(uint8_t state_count, uint64_t budget, std::optional<Box> last_box = {})
    -> Enumeration;


/// What an island grows into in a pre-run.
enum class Outcome : uint8_t
{
    Vanished,             ///< the field became uniform
    Periodic,             ///< still life or oscillator: repeats in place
    Spaceship,            ///< repeats shifted
    SpaceshipDebris,      ///< splits into parts apart forever, each periodic alone,
                          ///< at least one of them a spaceship
    BoundedAperiodic,     ///< no repeat, the box grew by less than `growth` both ways
    GrowsLine,            ///< the width or the height grew by `growth` or more, not both
    GrowsStillInterior,   ///< both grew; the interior is still (at most
                          ///< `still_share` changes), >= 2 states
    GrowsActiveInterior,  ///< both grew; the interior changes more (or is empty)
    Merged                ///< reached a frame of an earlier island
};

auto outcome_name(Outcome outcome) -> std::string_view;

struct PreRunOptions final
{
    /// Number of steps T.
    uint32_t steps{64};

    /// Transient t0: growth is measured between steps t0 and T.
    uint32_t transient{10};

    /// The growth G of the box's width or height between t0 and T that counts
    /// as growing.
    uint32_t growth{8};

    /// The interior depth d: the interior is the cells at least d cells from the
    /// edge of the box.
    uint32_t interior_depth{4};

    /// The interior counts as still when at most this share of its cells
    /// changed over the last period of the background (fractal fillers keep
    /// changing a few cells inside; chaotic growth changes 10% or more).
    double still_share{0.05};

    /// Merging is checked on frames whose box has at most this many cells
    /// (islands meet early, while small; hashing every frame of large patterns
    /// would be most of the cost).
    uint32_t merge_cells{1024};

    /// The early stop: at this step (0: never; it applies only strictly between
    /// t0 and T) an island growing in all directions at least at early_speed
    /// (measured from t0 as at T) whose interior changed by more than
    /// early_share (measured as at T) ends as GrowsActiveInterior, with
    /// steps_run equal to this step. Such chaotic growth is most of the cost of
    /// pre-runs (the box grows as t, the work as t^3). early_share is well above
    /// still_share: fractal fills may still change up to about a third of their
    /// interior at step 24, chaotic growth mostly half or more.
    uint32_t early_step{24};

    /// The growth speed from which the early stop applies.
    double early_speed{0.75};

    /// The share of changed interior cells above which the early stop applies.
    double early_share{0.25};

    /// Spaceships with debris: an island ending as BoundedAperiodic or GrowsLine
    /// whose frame at T does not split (`split_debris`) is evolved again to this
    /// step and split there (if above T); 0 turns the analysis off.
    uint32_t debris_steps{256};

    /// The most steps the parts of a split run alone before each must have
    /// repeated.
    uint32_t part_steps{256};
};

/// A spaceship found as a part of a split frame: its period and shift per period,
/// and the ship as an island in the phase with the smallest box area (ties: fewer
/// cells, then the smallest canonical island: background, then offsets), canonical;
/// so the same ship has the same island whatever phase it was first seen in.
struct Ship final
{
    uint32_t period{};
    int32_t dx{};
    int32_t dy{};
    Island island;
};

/// The result of the pre-run of one island.
struct PreRunResult final
{
    Outcome outcome{};

    /// The period: of the repeat for Periodic and Spaceship; 0 otherwise.
    uint32_t period{};

    /// The shift per period of a spaceship (for SpaceshipDebris, period and shift
    /// are of the fastest ship: largest max(|dx|, |dy|) / period, the first of
    /// equals).
    int32_t dx{};
    int32_t dy{};

    /// Spaceship, SpaceshipDebris: the number of ship parts (1 for Spaceship), the
    /// distinct ships in the order found (as `Ship::island`), and for
    /// SpaceshipDebris the cells of the other parts in the frame that was split.
    uint32_t ships{};
    std::vector<Island> ship_islands;
    uint32_t debris_cells{};

    /// The step at which the outcome was seen: when the field became uniform,
    /// when the repeat (or merge) was found, the step of the frame that was split
    /// (SpaceshipDebris), else T.
    uint32_t found_step{};

    /// For Merged: the ordinal of the earlier island whose frame was reached,
    /// and the ordinal at the end of the chain of merges (an island not merged);
    /// -1 otherwise.
    int64_t merged_into{-1};
    int64_t merged_root{-1};

    /// The box and the count of non-background cells of the last frame (of the
    /// frame that was split for SpaceshipDebris).
    uint32_t width{};
    uint32_t height{};
    uint32_t cells{};

    /// The mean growth of the box per side and step between t0 and T, in the
    /// direction that grew more (1: the light speed); 0 if the run ended earlier.
    double growth_speed{};

    /// For growth in all directions: the share of the interior's cells that
    /// changed over the last period of the background; NaN otherwise or with an
    /// empty interior.
    double interior_change{std::numeric_limits<double>::quiet_NaN()};

    /// Steps computed.
    uint32_t steps_run{};
};

/// The pre-runs of `islands` in order (rule `map9`, i.e. on a torus large enough
/// not to wrap: exact), merging an island into an earlier one when it reaches
/// a frame (background state and pattern up to position and the symmetries of
/// the square; boxes of at most `merge_cells` cells) that the earlier one went
/// through. Validates the rule for the
/// torus and each island's offsets (std::invalid_argument).
auto pre_run(const SumRule& rule, std::span<const Island> islands,
             const PreRunOptions& options = {}) -> std::vector<PreRunResult>;


/// The frame of an island's evolution at a step: the background state and the
/// pattern of cells that differ from it, with the position of its box relative
/// to the island's initial box (cells as offsets from the background).
struct Frame final
{
    State background{};
    int32_t x{};
    int32_t y{};
    uint32_t width{};
    uint32_t height{};
    std::vector<State> offsets;
};

/// The frame after `steps` steps of exact evolution (no merging, no early end);
/// for tests and for showing an island.
auto evolve(const SumRule& rule, const Island& island, uint32_t steps) -> Frame;


/// Frames with more cells other than the background are not split (the cost of
/// running big parts alone; frames of ships with debris are small).
constexpr auto split_cell_limit = size_t{4096};

/// A frame split into parts that stay apart forever on the plane.
struct Debris final
{
    /// The parts that are spaceships, in the order of the parts (the first cell
    /// of each, row by row); equal ships appear as often as they occur.
    std::vector<Ship> ships;

    /// The number of parts, and the cells of the parts that are not ships.
    uint32_t parts{};
    uint32_t debris_cells{};
};

/// Splits a frame (vibe 000014, A4; ca_gold_pan/doc/init-islands.md): the
/// initial parts are the groups of cells other than the background linked at
/// Chebyshev distance 2 or less; all parts run alone, in step, and two parts
/// coming within 2 cells of each other are merged and the run restarts from the
/// frame (parts farther apart do not interact, so the parts' runs are the real
/// evolution). When every part has repeated (shifted or not; a part that
/// vanishes counts as repeated), each pair must be apart forever: along some
/// axis their boxes are at least 3 cells apart at every step of a common
/// period, and their relative shift over it does not shrink the gap. No result
/// with fewer than 2 parts, without a ship, if a part has not repeated within
/// `part_steps` steps, if a part alone grows past 2 c + 64 cells (c the frame's
/// cells; a puffer's engine rebuilding its trail), if a common period exceeds
/// 4 `part_steps`, or if the frame has more than `split_cell_limit` cells.
auto split_debris(const SumRule& rule, const Frame& frame, uint32_t part_steps = 256)
    -> std::optional<Debris>;


/// Which pre-run outcomes go on to full runs.
struct Profile final
{
    enum class Kind : uint8_t
    {
        /// Spaceships, bounded aperiodic, line growers, and growth in all
        /// directions with an active interior slower than `max_speed`
        /// (methuselahs).
        Movers,

        /// Growth in all directions with a still interior of at least two
        /// states (fractal fillers); spaceships if `keep_spaceships`.
        Fillers
    };

    Kind kind{Kind::Movers};
    double max_speed{0.75};
    bool keep_spaceships{false};
};

auto kept(const Profile& profile, const PreRunResult& result) -> bool;

} // namespace ca::init_islands
