/** @file
 * @brief One time step of a sum-based cellular automaton on the CPU.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/step.hpp"

#include <algorithm>
#include <format>
#include <stdexcept>


namespace ca {

namespace {

/// A map together with its size, for range-checked lookups.
struct Map final
{
    const State* data;
    unsigned size;

    explicit Map(const std::vector<State>& map) :
        data{map.data()},
        size{static_cast<unsigned>(map.size())}
    {}

    auto operator()(State state, int sum) const -> State
    {
        if (static_cast<unsigned>(sum) >= size)
            throw std::out_of_range(std::format(
                "ca::step: neighborhood sum {} is out of map range [0, {})",
                sum, size));
        return next_state(data, state, sum);
    }
};


template <bool CountSelf>
auto step_torus(
    State* dst, const State* src, size_t w, size_t h, const SumRule& rule)
    -> void
{
    auto map = Map{rule.map9};

    for (size_t y=0; y<h; ++y)
    {
        const auto* p = src + ((y + h - 1) % h) * w;
        const auto* c = src + y * w;
        const auto* n = src + ((y + 1) % h) * w;
        auto* d = dst + y * w;

        auto cell = [&](size_t xl, size_t x, size_t xr)
        {
            int sum =
                p[xl] + p[x] + p[xr] +
                c[xl] +        c[xr] +
                n[xl] + n[x] + n[xr];
            if constexpr (CountSelf)
                sum += c[x];
            d[x] = map(c[x], sum);
        };

        cell(w-1, 0, 1 % w);
        for (size_t x=1; x+1<w; ++x)
            cell(x-1, x, x+1);
        if (w > 1)
            cell(w-2, w-1, 0);
    }
}


template <bool CountSelf, bool HasPrev, bool HasNext>
auto step_rect_row(
    State* d,
    const State* p,
    const State* c,
    const State* n,
    size_t w,
    Map edge_map,
    Map inner_map)
    -> void
{
    auto column = [&](size_t x) -> int
    {
        int result = c[x];
        if constexpr (HasPrev)
            result += p[x];
        if constexpr (HasNext)
            result += n[x];
        return result;
    };

    auto cell = [&](Map map, int sum, size_t x)
    {
        if constexpr (!CountSelf)
            sum -= c[x];
        d[x] = map(c[x], sum);
    };

    cell(edge_map, column(0) + column(1), 0);
    for (size_t x=1; x+1<w; ++x)
        cell(inner_map, column(x-1) + column(x) + column(x+1), x);
    cell(edge_map, column(w-2) + column(w-1), w-1);
}


template <bool CountSelf>
auto step_rect(
    State* dst, const State* src, size_t w, size_t h, const SumRule& rule)
    -> void
{
    auto map9 = Map{rule.map9};
    auto map6 = Map{rule.map6};
    auto map4 = Map{rule.map4};

    auto line = [&](auto* cells, size_t y) { return cells + y*w; };

    step_rect_row<CountSelf, false, true>(
        line(dst, 0), nullptr, line(src, 0), line(src, 1), w, map4, map6);
    for (size_t y=1; y+1<h; ++y)
        step_rect_row<CountSelf, true, true>(
            line(dst, y), line(src, y-1), line(src, y), line(src, y+1),
            w, map6, map9);
    step_rect_row<CountSelf, true, false>(
        line(dst, h-1), line(src, h-2), line(src, h-1), nullptr,
        w, map4, map6);
}

} // anonymous namespace


auto step(
    std::span<State> out,
    std::span<const State> in,
    Size size,
    const SumRule& rule,
    Topology topology) -> void
{
    auto cell_count = size.cell_count();
    if (in.size() != cell_count || out.size() != cell_count)
        throw std::invalid_argument(std::format(
            "ca::step: field {}x{} needs {} cells, got {} (in) and {} (out)",
            size.width, size.height, cell_count, in.size(), out.size()));

    if (cell_count == 0)
        return;

    auto overlap =
        in.data() < out.data() + out.size() &&
        out.data() < in.data() + in.size();
    if (overlap)
        throw std::invalid_argument("ca::step: in and out overlap");

    validate(rule, topology);

    auto w = size_t{size.width};
    auto h = size_t{size.height};

    switch (topology)
    {
        case Topology::Torus:
            if (rule.count_self)
                step_torus<true>(out.data(), in.data(), w, h, rule);
            else
                step_torus<false>(out.data(), in.data(), w, h, rule);
            break;

        case Topology::Rect:
            if (w < 2 || h < 2)
                std::ranges::copy(in, out.begin());
            else if (rule.count_self)
                step_rect<true>(out.data(), in.data(), w, h, rule);
            else
                step_rect<false>(out.data(), in.data(), w, h, rule);
            break;
    }
}

} // namespace ca
