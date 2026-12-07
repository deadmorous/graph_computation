/** @file
 * @brief Tests for deterministic initial states.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/initial_state.hpp"

#include <gtest/gtest.h>

#include <algorithm>


namespace {

auto generate(ca::Size size, const ca::InitSpec& spec, uint64_t seed)
    -> std::vector<ca::State>
{
    auto field = std::vector<ca::State>(size.cell_count());
    ca::generate_initial_state(field, size, spec, seed);
    return field;
}

auto count(const std::vector<ca::State>& field, ca::State state) -> long
{
    return std::ranges::count(field, state);
}

} // anonymous namespace


TEST(Ca_InitialState, Validate)
{
    auto spec = ca::InitSpec{};
    EXPECT_NO_THROW(ca::validate(spec, 2));
    EXPECT_THROW(ca::validate(spec, 1), std::invalid_argument);

    spec.weights = {0, 0};
    EXPECT_THROW(ca::validate(spec, 2), std::invalid_argument);

    spec.weights = {0xffffffffu, 1};
    EXPECT_THROW(ca::validate(spec, 2), std::invalid_argument);

    spec.weights = {1};
    spec.outer_state = 2;
    EXPECT_THROW(ca::validate(spec, 2), std::invalid_argument);
    EXPECT_NO_THROW(ca::validate(spec, 3));
}

TEST(Ca_InitialState, RandomFill)
{
    auto size = ca::Size{200, 100};
    auto spec = ca::InitSpec{
        .region = ca::InitRegion::Whole,
        .weights = {1, 2, 1}
    };

    auto field = generate(size, spec, 7);
    EXPECT_NEAR(count(field, 0), 5000, 300);
    EXPECT_NEAR(count(field, 1), 10000, 300);
    EXPECT_NEAR(count(field, 2), 5000, 300);

    // Same seed: same field; another seed: another field.
    EXPECT_EQ(generate(size, spec, 7), field);
    EXPECT_NE(generate(size, spec, 8), field);

    // Zero weights produce no such states.
    spec.weights = {0, 1, 0};
    field = generate(size, spec, 7);
    EXPECT_EQ(count(field, 1), long(size.cell_count()));
}

TEST(Ca_InitialState, SinglePixel)
{
    auto size = ca::Size{9, 6};
    auto spec = ca::InitSpec{
        .region = ca::InitRegion::Square,
        .radius = 0,
        .outer_state = 0,
        .weights = {0, 0, 1}
    };
    auto field = generate(size, spec, 1);
    auto expected = std::vector<ca::State>(size.cell_count(), 0);
    expected[3*9 + 4] = 2;
    EXPECT_EQ(field, expected);
}

TEST(Ca_InitialState, Regions)
{
    auto size = ca::Size{21, 21};
    auto spec = ca::InitSpec{
        .region = ca::InitRegion::Square,
        .radius = 2,
        .outer_state = 1,
        .weights = {1}  // all random cells are 0
    };
    auto field = generate(size, spec, 1);
    EXPECT_EQ(count(field, 0), 25);
    for (int y=8; y<=12; ++y)
        for (int x=8; x<=12; ++x)
            EXPECT_EQ(field[y*21 + x], 0);

    spec.region = ca::InitRegion::Disk;
    spec.radius = 3;
    field = generate(size, spec, 1);
    // Points with dx² + dy² <= 9: 29
    EXPECT_EQ(count(field, 0), 29);
    EXPECT_EQ(field[10*21 + 13], 0);
    EXPECT_EQ(field[13*21 + 13], 1);

    // A region larger than the field covers all of it.
    spec.radius = 100;
    field = generate(size, spec, 1);
    EXPECT_EQ(count(field, 0), long(size.cell_count()));
}

TEST(Ca_InitialState, CellsDependOnlyOnSeedAndIndex)
{
    // A random cell inside a region has the same state as in a random fill
    // with the same seed: the region only decides which cells are random.
    auto size = ca::Size{30, 20};
    auto fill = generate(size, {.weights = {1, 1, 1}}, 5);
    auto disk = generate(
        size,
        {.region = ca::InitRegion::Disk, .radius = 6, .outer_state = 0,
         .weights = {1, 1, 1}},
        5);
    auto center = 10*30 + 15;
    EXPECT_EQ(disk[center], fill[center]);
    EXPECT_EQ(disk[center + 5], fill[center + 5]);
}

TEST(Ca_InitialState, Errors)
{
    auto field = std::vector<ca::State>(10);
    EXPECT_THROW(
        ca::generate_initial_state(field, {3, 3}, {}, 0),
        std::invalid_argument);
    EXPECT_THROW(
        ca::generate_initial_state(field, {5, 2}, {.weights = {0}}, 0),
        std::invalid_argument);
}
