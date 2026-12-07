/** @file
 * @brief Tests for context entropy.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/metrics/context_entropy.hpp"

#include "ca/initial_state.hpp"
#include "ca/run.hpp"

#include <gtest/gtest.h>


namespace {

auto random_field(ca::Size size, uint8_t state_count, uint64_t seed)
    -> std::vector<ca::State>
{
    auto field = std::vector<ca::State>(size.cell_count());
    ca::generate_initial_state(
        field, size, {.weights = std::vector<uint32_t>(state_count, 1)}, seed);
    return field;
}

} // anonymous namespace


TEST(Ca_ContextEntropy, CoarseGrain)
{
    // 5x4 field -> 2x2, last column dropped
    auto field = std::vector<ca::State>{
        0, 0,  1, 2,  9,
        0, 1,  2, 1,  9,

        1, 0,  3, 3,  9,
        0, 1,  4, 4,  9
    };
    auto out = std::vector<ca::State>(4);
    ca::metrics::coarse_grain(field, {5, 4}, out);
    // Blocks: majority 0; tie 1/2 -> 1 (top-left cell);
    // tie 1/0 -> 1 (top-left cell); tie 3/4 -> 3 (top-left cell)
    EXPECT_EQ(out, (std::vector<ca::State>{0, 1, 1, 3}));

    EXPECT_THROW(ca::metrics::coarse_grain(field, {5, 4}, std::span(out).first(3)),
                 std::invalid_argument);
}

TEST(Ca_ContextEntropy, Values)
{
    using ca::metrics::context_entropy;
    auto size = ca::Size{256, 256};

    // Uniform: 0
    EXPECT_EQ(context_entropy(std::vector<ca::State>(size.cell_count(), 1), size, 2), 0);

    // Checkerboard and stripes: fully predictable from the context
    auto board = std::vector<ca::State>(size.cell_count());
    auto stripes = board;
    for (uint32_t y=0; y<size.height; ++y)
        for (uint32_t x=0; x<size.width; ++x)
        {
            board[y*size.width + x] = (x + y) % 2;
            stripes[y*size.width + x] = (x / 3) % 3;
        }
    EXPECT_NEAR(context_entropy(board, size, 2), 0, 1e-12);
    EXPECT_NEAR(context_entropy(stripes, size, 3), 0, 1e-12);

    // Noise: close to 1 when there are many more cells than bins
    EXPECT_GT(context_entropy(random_field(size, 2, 1), size, 2), 0.99);
    EXPECT_GT(context_entropy(random_field(size, 3, 1), size, 3), 0.97);

    // Hashed contexts (more than 10 states) still work
    auto h = context_entropy(random_field(size, 16, 1), size, 16);
    EXPECT_GT(h, 0.5);
    EXPECT_LE(h, 1);

    // State count 1 and empty fields
    EXPECT_EQ(context_entropy(std::vector<ca::State>(4, 0), {2, 2}, 1), 0);
    EXPECT_EQ(context_entropy({}, {0, 0}, 2), 0);
}

TEST(Ca_ContextEntropy, Metric)
{
    // Frozen rule from noise: the same value in all time bins
    auto spec = ca::RunSpec{
        .rule = {.state_count = 2, .map9 = std::vector<ca::State>(9, ca::NoChange)},
        .init = {.weights = {1, 1}},
        .seed = 1,
        .size = {128, 128},
        .steps = 10,
        .time_bins = 5
    };
    auto metrics = std::vector<ca::metrics::MetricPtr>{};
    metrics.push_back(std::make_unique<ca::metrics::ContextEntropy>());
    ca::run(spec, metrics);
    auto r = ca::Record{};
    metrics[0]->finish(r);

    for (auto name : {"ctx_entropy", "ctx_entropy_s2", "ctx_entropy_s4"})
    {
        auto series = std::get<std::vector<double>>(*r.find(name));
        ASSERT_EQ(series.size(), 5) << name;
        for (auto v : series)
            EXPECT_EQ(v, series.back()) << name;
        auto final_name = std::string{name} + "_final";
        EXPECT_EQ(std::get<double>(*r.find(final_name)), series.back());
    }
    EXPECT_GT(std::get<double>(*r.find("ctx_entropy_final")), 0.9);

    // A field too small for coarse scales
    spec.size = {3, 3};
    metrics[0] = std::make_unique<ca::metrics::ContextEntropy>();
    ca::run(spec, metrics);
    r = {};
    metrics[0]->finish(r);
    EXPECT_NE(r.find("ctx_entropy"), nullptr);
    EXPECT_NE(r.find("ctx_entropy_s2"), nullptr);   // 1x1
    EXPECT_EQ(r.find("ctx_entropy_s4"), nullptr);   // 0x0
}
