/** @file
 * @brief Parameters of a deterministic initial state of a cellular automaton.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "gc_app/types/ca_init_spec.hpp"

#include <format>
#include <stdexcept>


namespace gc_app {

namespace {

auto init_region(const std::string& name) -> ca::InitRegion
{
    if (name == "whole")
        return ca::InitRegion::Whole;
    if (name == "disk")
        return ca::InitRegion::Disk;
    if (name == "square")
        return ca::InitRegion::Square;
    throw std::invalid_argument(std::format(
        "Unknown initial state region '{}', expected whole, disk or square",
        name));
}

} // anonymous namespace


auto to_ca_init_spec(const CaInitSpec& spec, uint8_t state_count)
    -> ca::InitSpec
{
    auto result = ca::InitSpec{
        .region = init_region(spec.region),
        .radius = spec.radius,
        .outer_state = spec.outer_state,
        .weights = spec.weights
    };
    if (result.weights.empty())
        result.weights.assign(state_count, 1);
    ca::validate(result, state_count);
    return result;
}

} // namespace gc_app
