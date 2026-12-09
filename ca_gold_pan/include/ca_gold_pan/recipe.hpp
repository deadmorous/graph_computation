/** @file
 * @brief Initial-state recipes: `gc` graphs that make the initial field of a run.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include "ca/field.hpp"

#include <cstdint>
#include <memory>
#include <string_view>
#include <vector>


namespace ca_gold_pan {

/// An initial-state recipe (`vibes/000003_scanner-plan.md`, M1): a `gc` file
/// whose `graph` section uses `gc_app` nodes. The contract:
/// - graph inputs `seed` (U64), `size` (UintSize) and `state_count` (U8)
///   exist; the runner sets them, all other inputs are fixed in the recipe;
/// - the node named `initial_state` has an output port `image`
///   (`I8Image`) with the field: `size` cells, states below `state_count`.
///
/// The recipe must be deterministic: the same inputs give the same field.
///
/// The graph is parsed and compiled once; `initial_state()` changes only
/// the runner's inputs, so the graph's incremental evaluation recomputes
/// only what depends on them. Not thread-safe: use one object per thread.
class Recipe final
{
public:
    /// Parses and compiles a recipe from the text of a `gc` file. File paths
    /// in the recipe (e.g. of `image_loader`) must be absolute or relative to
    /// the current directory. Throws `std::invalid_argument` (or another
    /// `std::exception`) if the text is not a valid recipe.
    explicit Recipe(std::string_view text);

    ~Recipe();
    Recipe(Recipe&&) noexcept;
    auto operator=(Recipe&&) noexcept -> Recipe&;

    /// The initial field for a run, `size.cell_count()` cells row by row.
    /// Throws `std::invalid_argument` if the recipe's output doesn't fit
    /// (wrong size, or a state not below `state_count`).
    auto initial_state(ca::Size size, uint64_t seed, uint8_t state_count)
        -> std::vector<ca::State>;

private:
    struct Impl;
    std::unique_ptr<Impl> impl_;
};

} // namespace ca_gold_pan
