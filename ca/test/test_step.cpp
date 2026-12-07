/** @file
 * @brief Tests for ca::step.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/step.hpp"

#include <gtest/gtest.h>

#include <random>


namespace {

auto life_rule() -> ca::SumRule
{
    return {
        .state_count = 2,
        .count_self = false,
        .map9 = {0, 0, ca::NoChange, 1, 0, 0, 0, 0, 0},
        .map6 = {0, 0, ca::NoChange, 1, 0, 0},
        .map4 = {0, 0, ca::NoChange, 1}
    };
}

auto random_rule(std::mt19937& rng, uint8_t state_count, bool count_self)
    -> ca::SumRule
{
    // Values in [0, state_count]; state_count stands for NoChange
    auto dist = std::uniform_int_distribution<int>(0, state_count);
    auto random_map = [&](int neighborhood_size)
    {
        auto map = std::vector<ca::State>(
            ca::required_map_size(state_count, count_self, neighborhood_size));
        for (auto& v : map)
        {
            auto r = dist(rng);
            v = static_cast<ca::State>(r == state_count ? ca::NoChange : r);
        }
        return map;
    };
    return {
        .state_count = state_count,
        .count_self = count_self,
        .map9 = random_map(9),
        .map6 = random_map(6),
        .map4 = random_map(4)
    };
}

auto random_field(std::mt19937& rng, ca::Size size, uint8_t state_count)
    -> std::vector<ca::State>
{
    auto dist = std::uniform_int_distribution<int>(0, state_count-1);
    auto result = std::vector<ca::State>(size.cell_count());
    for (auto& v : result)
        v = static_cast<ca::State>(dist(rng));
    return result;
}

// Straightforward implementation of the step, used as the reference.
auto reference_step(
    const std::vector<ca::State>& in,
    ca::Size size,
    const ca::SumRule& rule,
    ca::Topology topology) -> std::vector<ca::State>
{
    auto w = int(size.width);
    auto h = int(size.height);
    if (topology == ca::Topology::Rect && (w < 2 || h < 2))
        return in;

    auto out = std::vector<ca::State>(in.size());
    for (int y=0; y<h; ++y)
        for (int x=0; x<w; ++x)
        {
            auto sum = 0;
            auto cells = 0;
            for (int dy=-1; dy<=1; ++dy)
                for (int dx=-1; dx<=1; ++dx)
                {
                    auto nx = x + dx;
                    auto ny = y + dy;
                    if (topology == ca::Topology::Torus)
                    {
                        nx = (nx + w) % w;
                        ny = (ny + h) % h;
                    }
                    else if (nx < 0 || nx >= w || ny < 0 || ny >= h)
                        continue;
                    ++cells;
                    if (dx == 0 && dy == 0 && !rule.count_self)
                        continue;
                    sum += in[ny*w + nx];
                }
            const auto& map =
                cells == 9 ? rule.map9 :
                cells == 6 ? rule.map6 :
                             rule.map4;
            auto mapped = map.at(sum);
            auto state = in[y*w + x];
            out[y*w + x] = mapped == ca::NoChange ? state : mapped;
        }
    return out;
}

auto step(
    const std::vector<ca::State>& in,
    ca::Size size,
    const ca::SumRule& rule,
    ca::Topology topology) -> std::vector<ca::State>
{
    auto out = std::vector<ca::State>(in.size());
    ca::step(out, in, size, rule, topology);
    return out;
}

} // anonymous namespace


TEST(Ca_Step, MatchesReference)
{
    auto rng = std::mt19937{12345};
    auto sizes = std::vector<ca::Size>{
        {1, 1}, {1, 5}, {5, 1}, {2, 2}, {2, 3}, {3, 2},
        {3, 3}, {4, 7}, {17, 13}, {64, 64}};

    for (auto topology : {ca::Topology::Torus, ca::Topology::Rect})
        for (auto count_self : {false, true})
            for (uint8_t state_count : {1, 2, 3, 5, 10})
                for (auto size : sizes)
                    for (int trial=0; trial<3; ++trial)
                    {
                        auto rule = random_rule(rng, state_count, count_self);
                        auto field = random_field(rng, size, state_count);
                        for (int i=0; i<3; ++i)
                        {
                            auto expected =
                                reference_step(field, size, rule, topology);
                            auto actual = step(field, size, rule, topology);
                            ASSERT_EQ(actual, expected)
                                << "topology " << int(topology)
                                << ", count_self " << count_self
                                << ", state_count " << int(state_count)
                                << ", size " << size.width << 'x' << size.height
                                << ", step " << i;
                            field = actual;
                        }
                    }
}

TEST(Ca_Step, LifeGlider)
{
    // A glider moves by one cell diagonally every 4 generations.
    auto size = ca::Size{8, 8};
    auto field = std::vector<ca::State>(size.cell_count(), 0);
    auto set = [&](std::vector<ca::State>& f, int x, int y)
    { f[((y + 8) % 8) * 8 + (x + 8) % 8] = 1; };

    auto glider = [&](int x0, int y0)
    {
        auto f = std::vector<ca::State>(size.cell_count(), 0);
        set(f, x0+1, y0);
        set(f, x0+2, y0+1);
        set(f, x0,   y0+2);
        set(f, x0+1, y0+2);
        set(f, x0+2, y0+2);
        return f;
    };

    auto rule = life_rule();
    field = glider(0, 0);
    for (int i=1; i<=32; ++i)
    {
        field = step(field, size, rule, ca::Topology::Torus);
        if (i % 4 == 0)
        {
            ASSERT_EQ(field, glider(i/4, i/4)) << "generation " << i;
        }
    }
}

TEST(Ca_Step, Errors)
{
    auto rule = life_rule();
    auto size = ca::Size{4, 4};
    auto in = std::vector<ca::State>(16, 0);
    auto out = std::vector<ca::State>(16, 0);

    // Size mismatch
    EXPECT_THROW(
        ca::step(std::span(out).first(15), in, size, rule, ca::Topology::Torus),
        std::invalid_argument);

    // Overlap
    EXPECT_THROW(
        ca::step(in, in, size, rule, ca::Topology::Torus),
        std::invalid_argument);

    // Invalid rule
    auto bad_rule = rule;
    bad_rule.map9.pop_back();
    EXPECT_THROW(
        ca::step(out, in, size, bad_rule, ca::Topology::Torus),
        std::invalid_argument);

    // States out of range
    in[5] = 9;
    EXPECT_THROW(
        ca::step(out, in, size, rule, ca::Topology::Torus),
        std::out_of_range);
    in[5] = 254;
    EXPECT_THROW(
        ca::step(out, in, size, rule, ca::Topology::Torus),
        std::out_of_range);

    // Empty field is fine
    EXPECT_NO_THROW(ca::step({}, {}, {0, 0}, rule, ca::Topology::Torus));
}
