/** @file
 * @brief Tests for spatial correlation and Euler numbers.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/metrics/spatial.hpp"

#include "ca/initial_state.hpp"

#include <gtest/gtest.h>


namespace {

/// Feeds one frame as the only (sampled) step and returns the record.
auto measure(ca::metrics::Metric& m, std::span<const ca::State> frame,
             ca::Size size, uint8_t k) -> ca::Record
{
    auto info = ca::metrics::RunInfo{
        .size = size, .state_count = k, .step_count = 1, .time_bins = 1};
    m.start(info, frame);
    m.step(1, frame, frame);
    auto r = ca::Record{};
    m.finish(r);
    return r;
}

auto field(ca::Size size, std::initializer_list<std::pair<int, int>> ones)
    -> std::vector<ca::State>
{
    auto f = std::vector<ca::State>(size.cell_count(), 0);
    for (auto [x, y] : ones)
        f[y * size.width + x] = 1;
    return f;
}

auto objects(std::span<const ca::State> f, ca::Size size) -> int64_t
{
    auto m = ca::metrics::Euler{};
    return std::get<int64_t>(*measure(m, f, size, 2).find("objects_final"));
}

} // anonymous namespace


TEST(Ca_Spatial, QuadClass)
{
    using ca::cell::quad_class;
    EXPECT_EQ(quad_class(1, 0, 0, 0, 1), 1);
    EXPECT_EQ(quad_class(1, 1, 0, 1, 1), 3);
    EXPECT_EQ(quad_class(1, 0, 0, 1, 1), 2);
    EXPECT_EQ(quad_class(0, 1, 1, 0, 1), 2);
    EXPECT_EQ(quad_class(1, 1, 0, 0, 1), 0);
    EXPECT_EQ(quad_class(1, 1, 1, 1, 1), 0);
    EXPECT_EQ(quad_class(0, 0, 0, 0, 1), 0);
}

TEST(Ca_Spatial, Euler)
{
    auto size = ca::Size{16, 16};

    auto m = ca::metrics::Euler{};
    auto pixel = field(size, {{5, 5}});
    auto r = measure(m, pixel, size, 2);
    // The zeros form a torus with a hole: Euler number -1.
    EXPECT_EQ(std::get<std::vector<double>>(*r.find("euler_final")),
              (std::vector<double>{-1, 1}));
    EXPECT_EQ(std::get<int64_t>(*r.find("objects_final")), 1);
    EXPECT_EQ(std::get<std::vector<double>>(*r.find("object_density")),
              (std::vector<double>{1000. / 256}));

    EXPECT_EQ(objects(field(size, {}), size), 0);
    EXPECT_EQ(objects(field(size, {{1, 1}, {5, 5}}), size), 2);
    EXPECT_EQ(objects(field(size, {{1, 1}, {2, 2}}), size), 1);    // diagonal
    EXPECT_EQ(objects(field(size, {{1, 1}, {3, 1}, {8, 9}}), size), 3);

    // A ring: one object with one hole
    EXPECT_EQ(objects(field(size, {{1, 1}, {2, 1}, {3, 1}, {1, 2}, {3, 2},
                                   {1, 3}, {2, 3}, {3, 3}}), size), 0);

    // Across the torus edge
    EXPECT_EQ(objects(field(size, {{15, 4}, {0, 4}}), size), 1);
}

TEST(Ca_Spatial, Correlation)
{
    auto size = ca::Size{32, 32};
    auto corr = [&](std::span<const ca::State> f, uint8_t k)
    {
        auto m = ca::metrics::SpatialCorrelation{};
        return std::get<std::vector<double>>(
            *measure(m, f, size, k).find("spatial_corr_final"));
    };

    // Uniform
    for (auto v : corr(field(size, {}), 2))
        EXPECT_EQ(v, 0);

    // Checkerboard: -1 at odd offsets, 1 at even ones
    auto board = std::vector<ca::State>(size.cell_count());
    for (uint32_t y=0; y<size.height; ++y)
        for (uint32_t x=0; x<size.width; ++x)
            board[y * size.width + x] = (x + y) % 2;
    EXPECT_EQ(corr(board, 2), (std::vector<double>{-1, 1, 1, 1, 1}));

    // Noise: near 0
    auto noise = std::vector<ca::State>(size.cell_count());
    ca::generate_initial_state(noise, size, {.weights = {1, 1, 1}}, 3);
    for (auto v : corr(noise, 3))
        EXPECT_NEAR(v, 0, 0.05);
}
