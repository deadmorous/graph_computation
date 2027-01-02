/** @file
 * @brief Tests of islands as initial states (ca::init_islands).
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/init_islands.hpp"

#include "ca/rule_analysis.hpp"
#include "ca/rule_code.hpp"
#include "ca/step.hpp"

#include <gtest/gtest.h>

#include <map>
#include <stdexcept>
#include <utility>


namespace {

using namespace ca;
using namespace ca::init_islands;

const auto life = parse_rule_code("2n:00-100000");

auto island(std::string_view code, uint8_t n = 2) -> Island
{ return parse_island_code(code, n); }

auto pre_run_one(const SumRule& rule, std::string_view code,
                 const PreRunOptions& options = {}) -> PreRunResult
{
    auto islands = std::vector{island(code, rule.state_count)};
    return pre_run(rule, islands, options).front();
}

/// A frame at (0, 0) on background 0 from rows of digits ('.' for 0).
auto picture(std::initializer_list<std::string_view> rows) -> Frame
{
    auto f = Frame{.width = uint32_t(rows.begin()->size()), .height = uint32_t(rows.size())};
    for (auto row : rows)
        for (auto c : row)
            f.offsets.push_back(c == '.' ? State{0} : State(c - '0'));
    return f;
}

} // anonymous namespace


TEST(CaInitIslands, BoxOrder)
{
    auto expected = std::vector<Box>{
        {1, 1}, {2, 1}, {3, 1}, {2, 2}, {4, 1}, {5, 1}, {3, 2}, {6, 1}, {7, 1}, {4, 2},
        {8, 1}, {3, 3}, {9, 1}};
    auto box = Box{1, 1};
    for (size_t i=0; i+1<expected.size(); ++i)
    {
        EXPECT_EQ(box, expected[i]) << i;
        box = box_after(box);
    }
    EXPECT_EQ(box, expected.back());
    EXPECT_THROW(box_after({1, 2}), std::invalid_argument);
}

// Islands per box over all backgrounds, up to the 8 symmetries (the brute-force
// table of vibe 000014, "The question raised by initial islands").
TEST(CaInitIslands, CountsPerBox)
{
    auto table = std::map<std::pair<uint32_t, uint32_t>, std::vector<size_t>>{
        {{1, 1}, {2, 6, 12, 20}},
        {{2, 1}, {2, 9, 24, 50}},
        {{3, 1}, {4, 27, 96, 250}},
        {{2, 2}, {6, 45, 180, 525}},
        {{4, 1}, {6, 63, 312, 1050}},
        {{5, 1}, {12, 189, 1248, 5250}},
        {{3, 2}, {24, 486, 3840, 18750}},
        {{3, 3}, {132, 7452, 131520, 1222500}}};
    for (uint8_t n=2; n<=5; ++n)
    {
        auto last = n == 5 ? Box{3, 2} : Box{3, 3};
        auto e = enumerate(n, 10'000'000, last);
        EXPECT_EQ(e.last_complete_box, last);
        auto counts = std::map<std::pair<uint32_t, uint32_t>, size_t>{};
        for (const auto& i : e.islands)
            ++counts[{i.width, i.height}];
        for (const auto& [box, row] : table)
        {
            if (n < 5 || box != std::pair{3u, 3u})
            {
                EXPECT_EQ(counts[box], row[n - 2]) << box.first << "x" << box.second
                                                   << " at " << int(n) << " states";
            }
        }
    }
}

TEST(CaInitIslands, OrdinalsDoNotDependOnTheLimits)
{
    auto all = enumerate(3, 1000);
    EXPECT_EQ(all.islands.size(), 1000u);
    auto some = enumerate(3, 100);
    ASSERT_EQ(some.islands.size(), 100u);
    for (size_t i=0; i<some.islands.size(); ++i)
        EXPECT_EQ(some.islands[i], all.islands[i]) << i;
    auto boxed = enumerate(3, 1000, Box{2, 2});
    EXPECT_EQ(boxed.last_complete_box, (Box{2, 2}));
    EXPECT_EQ(boxed.islands.size(), 6u + 9 + 27 + 45);
    for (size_t i=0; i<boxed.islands.size(); ++i)
        EXPECT_EQ(boxed.islands[i], all.islands[i]) << i;
    EXPECT_EQ(enumerate(3, 0).islands.size(), 0u);
}

TEST(CaInitIslands, OrderWithinTheFirstBoxes)
{
    auto e = enumerate(3, 30);
    // Single pixels: offsets 1, 2, each on backgrounds 0, 1, 2 (background innermost).
    for (unsigned i=0; i<6; ++i)
    {
        EXPECT_EQ(e.islands[i].background, i % 3);
        EXPECT_EQ(e.islands[i].offsets, std::vector<State>{State(1 + i / 3)});
    }
    EXPECT_EQ(island_code(e.islands[6], 3), "B0:2x1:11");
    EXPECT_EQ(island_code(e.islands[9], 3), "B0:2x1:22");   // symmetric first
    EXPECT_EQ(island_code(e.islands[12], 3), "B0:2x1:12");
    // 3x1: two cells (101, symmetric) before three.
    EXPECT_EQ(island_code(e.islands[15], 3), "B0:3x1:101");
    EXPECT_EQ(e.last_complete_box, (Box{2, 1}));
}

TEST(CaInitIslands, Codes)
{
    auto i = island("B1:2x2:10/21", 3);
    EXPECT_EQ(i.background, 1);
    EXPECT_EQ(i.width, 2u);
    EXPECT_EQ(i.height, 2u);
    EXPECT_EQ(i.offsets, (std::vector<State>{1, 0, 2, 1}));
    EXPECT_EQ(island_code(i, 3), "B1:2x2:10/21");

    auto wide = Island{3, 2, 1, {1, 11}};
    EXPECT_EQ(island_code(wide, 12), "B3:2x1:0111");
    EXPECT_EQ(parse_island_code("B3:2x1:0111", 12), wide);

    EXPECT_THROW(parse_island_code("B0:2x2:10/00", 3), std::invalid_argument);  // not minimal
    EXPECT_THROW(parse_island_code("B0:2x2:13/11", 3), std::invalid_argument);  // offset 3
    EXPECT_THROW(parse_island_code("B3:1x1:1", 3), std::invalid_argument);      // background
    EXPECT_THROW(parse_island_code("B0:2x2:11", 3), std::invalid_argument);     // rows
    EXPECT_THROW(parse_island_code("B0:2x1:0101", 3), std::invalid_argument);   // digits
    EXPECT_THROW(parse_island_code("0:1x1:1", 3), std::invalid_argument);

    for (uint8_t n : {2, 3, 5})
        for (const auto& is : enumerate(n, 2000).islands)
            EXPECT_EQ(parse_island_code(island_code(is, n), n), is);
}

TEST(CaInitIslands, Place)
{
    auto field = place(island("B1:2x1:12", 3), 3, {5, 3});
    EXPECT_EQ(field, (std::vector<State>{1, 1, 1, 1, 1,
                                         1, 2, 0, 1, 1,
                                         1, 1, 1, 1, 1}));
    EXPECT_THROW(place(island("B1:2x1:12", 3), 3, {1, 3}), std::invalid_argument);
}

// The pre-run's evolution equals a run on a large torus.
TEST(CaInitIslands, EvolutionIsExact)
{
    auto rules = std::vector<SumRule>{
        life,
        parse_rule_code("3s:0-21--0120012-00120"),
        parse_rule_code("2s:1111100000"),                    // blinking background
        parse_rule_code("5s:123413111--011141-2-0130441231-124220")};
    auto size = Size{120, 120};
    for (const auto& rule : rules)
    {
        auto g = analysis::uniform_map(rule);
        auto islands = enumerate(rule.state_count, 60).islands;
        islands.push_back(enumerate(rule.state_count, 2000).islands.back());
        for (const auto& is : islands)
        {
            auto field = place(is, rule.state_count, size);
            auto next = field;
            auto bg = is.background;
            auto x0 = int32_t(size.width - is.width) / 2;
            auto y0 = int32_t(size.height - is.height) / 2;
            for (uint32_t t=1; t<=40; ++t)
            {
                step(next, field, size, rule, Topology::Torus);
                std::swap(field, next);
                bg = g[bg];
                if (t % 13 != 0 && t != 40)
                    continue;
                auto f = evolve(rule, is, t);
                ASSERT_EQ(f.background, bg);
                for (uint32_t y=0; y<size.height; ++y)
                    for (uint32_t x=0; x<size.width; ++x)
                    {
                        auto fx = int32_t(x) - x0 - f.x;
                        auto fy = int32_t(y) - y0 - f.y;
                        auto o = State{0};
                        if (fx >= 0 && fy >= 0 && fx < int32_t(f.width)
                            && fy < int32_t(f.height))
                            o = f.offsets[size_t(fy) * f.width + size_t(fx)];
                        ASSERT_EQ(field[size_t(y) * size.width + x],
                                  (bg + o) % rule.state_count)
                            << rule_code(rule) << " " << island_code(is, rule.state_count)
                            << " t=" << t << " at " << x << "," << y;
                    }
            }
        }
    }
}

TEST(CaInitIslands, LifePatterns)
{
    auto block = pre_run_one(life, "B0:2x2:11/11");
    EXPECT_EQ(block.outcome, Outcome::Periodic);
    EXPECT_EQ(block.period, 1u);

    auto blinker = pre_run_one(life, "B0:3x1:111");
    EXPECT_EQ(blinker.outcome, Outcome::Periodic);
    EXPECT_EQ(blinker.period, 2u);

    // The glider returns mirrored after 2 steps: period 4 with shift (1, 1).
    auto glider = pre_run_one(life, "B0:3x3:010/001/111");
    EXPECT_EQ(glider.outcome, Outcome::Spaceship);
    EXPECT_EQ(glider.period, 4u);
    EXPECT_EQ(glider.found_step, 2u);
    EXPECT_EQ(std::abs(glider.dx), 1);
    EXPECT_EQ(std::abs(glider.dy), 1);

    auto lwss = pre_run_one(life, "B0:5x4:01001/10000/10001/11110");
    EXPECT_EQ(lwss.outcome, Outcome::Spaceship);
    EXPECT_EQ(lwss.period, 4u);
    EXPECT_EQ(std::abs(lwss.dx) + std::abs(lwss.dy), 2);

    auto pixel = pre_run_one(life, "B0:1x1:1");
    EXPECT_EQ(pixel.outcome, Outcome::Vanished);
    EXPECT_EQ(pixel.found_step, 1u);

    // The R-pentomino runs for over 1000 steps: a methuselah, kept by movers.
    auto r = pre_run_one(life, "B0:3x3:011/110/010");
    EXPECT_NE(r.outcome, Outcome::Vanished);
    EXPECT_NE(r.outcome, Outcome::Periodic);
    EXPECT_NE(r.outcome, Outcome::Spaceship);
    EXPECT_EQ(r.found_step, 64u);
    EXPECT_LT(r.growth_speed, 0.75);
    EXPECT_TRUE(kept(Profile{}, r));
}

TEST(CaInitIslands, BlinkingBackground)
{
    // Inverted 9-cell majority: uniform 0 and 1 swap every step.
    auto rule = parse_rule_code("2s:1111100000");
    auto pixel = pre_run_one(rule, "B0:1x1:1");
    EXPECT_EQ(pixel.outcome, Outcome::Vanished);
    EXPECT_EQ(pixel.found_step, 1u);
    // Repeats are found between frames on the same background only: even periods.
    auto islands = enumerate(2, 200).islands;
    for (const auto& r : pre_run(rule, islands))
    {
        if (r.outcome == Outcome::Periodic || r.outcome == Outcome::Spaceship)
        {
            EXPECT_EQ(r.period % 2, 0u);
        }
    }
}

TEST(CaInitIslands, EarlyStop)
{
    auto no_early = PreRunOptions{.early_step = 0};
    // Chaotic growth at the light speed ends at the early step, and would have been
    // chaotic growth at T as well, dropped by both profiles.
    auto chaotic = parse_rule_code("3n:111110-012-211111");
    auto islands = enumerate(3, 100).islands;
    auto early = pre_run(chaotic, islands);
    auto full = pre_run(chaotic, islands, no_early);
    auto stopped = 0;
    for (size_t i=0; i<islands.size(); ++i)
    {
        if (early[i].steps_run == 24 && full[i].steps_run == 64)
        {
            ++stopped;
            EXPECT_EQ(early[i].outcome, Outcome::GrowsActiveInterior);
            EXPECT_GT(early[i].interior_change, 0.25);
            EXPECT_EQ(full[i].outcome, Outcome::GrowsActiveInterior);
            EXPECT_FALSE(kept(Profile{}, full[i]));
        }
        else
        {
            EXPECT_EQ(early[i].outcome, full[i].outcome);
        }
    }
    EXPECT_GT(stopped, 20);

    // Fractal fills are not stopped: the same islands are kept by fillers.
    auto fractal = parse_rule_code("2n:--11--00-");
    auto islands2 = enumerate(2, 300).islands;
    auto fillers = Profile{.kind = Profile::Kind::Fillers};
    auto e2 = pre_run(fractal, islands2);
    auto f2 = pre_run(fractal, islands2, no_early);
    auto kept_fillers = 0;
    for (size_t i=0; i<islands2.size(); ++i)
    {
        EXPECT_EQ(kept(fillers, e2[i]), kept(fillers, f2[i])) << i;
        kept_fillers += kept(fillers, f2[i]);
    }
    EXPECT_GT(kept_fillers, 10);
}

TEST(CaInitIslands, Merging)
{
    // The L-tromino becomes the block after one step; the block is a later island.
    auto l_and_block = std::vector{island("B0:2x2:11/10"), island("B0:2x2:11/11")};
    auto results = pre_run(life, l_and_block);
    EXPECT_EQ(results[0].outcome, Outcome::Periodic);
    EXPECT_EQ(results[0].found_step, 2u);
    EXPECT_EQ(results[1].outcome, Outcome::Merged);
    EXPECT_EQ(results[1].merged_into, 0);
    EXPECT_EQ(results[1].merged_root, 0);
    EXPECT_EQ(results[1].found_step, 0u);

    // An island merged into a merged one gets the root of the chain.
    auto all = enumerate(2, 190).islands;
    auto r = pre_run(life, all);
    for (size_t i=0; i<r.size(); ++i)
        if (r[i].outcome == Outcome::Merged)
        {
            ASSERT_LT(r[i].merged_into, int64_t(i));
            ASSERT_NE(r[size_t(r[i].merged_root)].outcome, Outcome::Merged);
        }
}

TEST(CaInitIslands, Profiles)
{
    auto result = PreRunResult{};
    auto movers = Profile{};
    auto fillers = Profile{.kind = Profile::Kind::Fillers};
    auto with_ships = Profile{.kind = Profile::Kind::Fillers, .keep_spaceships = true};
    auto check = [&](Outcome o, bool m, bool f, bool fs, double speed = 0) {
        result.outcome = o;
        result.growth_speed = speed;
        EXPECT_EQ(kept(movers, result), m) << outcome_name(o);
        EXPECT_EQ(kept(fillers, result), f) << outcome_name(o);
        EXPECT_EQ(kept(with_ships, result), fs) << outcome_name(o);
    };
    check(Outcome::Vanished, false, false, false);
    check(Outcome::Periodic, false, false, false);
    check(Outcome::Spaceship, true, false, true);
    check(Outcome::SpaceshipDebris, true, false, true);
    check(Outcome::BoundedAperiodic, true, false, false);
    check(Outcome::GrowsLine, true, false, false);
    check(Outcome::GrowsStillInterior, false, true, true);
    check(Outcome::GrowsActiveInterior, true, false, false, 0.3);
    check(Outcome::GrowsActiveInterior, false, false, false, 0.8);
    check(Outcome::Merged, false, false, false);
}

TEST(CaInitIslands, Validation)
{
    auto is = std::vector{island("B0:1x1:1")};
    EXPECT_THROW(pre_run(life, is, {.steps = 10, .transient = 10}), std::invalid_argument);
    auto bad = std::vector{Island{0, 1, 1, {2}}};
    EXPECT_THROW(pre_run(life, bad), std::invalid_argument);
    EXPECT_THROW(enumerate(1, 10), std::invalid_argument);
}

TEST(CaInitIslands, Canonical)
{
    for (const auto& is : enumerate(3, 300).islands)
        EXPECT_EQ(canonical(is), is) << island_code(is, 3);
    // Every view of the glider has the same canonical form, with width >= height.
    auto a = canonical(island("B0:3x3:010/001/111"));
    EXPECT_EQ(canonical(island("B0:3x3:111/100/010")), a);
    EXPECT_EQ(canonical(island("B0:3x3:001/101/011")), a);    // transposed
    auto l = canonical(island("B1:1x3:1/0/1"));
    EXPECT_EQ(l.width, 3u);
    EXPECT_EQ(l.height, 1u);
}

TEST(CaInitIslands, SpaceshipIslands)
{
    auto glider = pre_run_one(life, "B0:3x3:010/001/111");
    EXPECT_EQ(glider.ships, 1u);
    ASSERT_EQ(glider.ship_islands.size(), 1u);
    EXPECT_EQ(glider.ship_islands[0], canonical(island("B0:3x3:010/001/111")));
    EXPECT_EQ(pre_run_one(life, "B0:2x2:11/11").ships, 0u);
    // Every phase of the glider (all 3x3 with 5 cells) gives the same ship.
    for (auto code : {"B0:3x3:101/011/010", "B0:3x3:001/101/011", "B0:3x3:100/011/110"})
    {
        auto r = pre_run_one(life, code);
        ASSERT_EQ(r.outcome, Outcome::Spaceship) << code;
        EXPECT_EQ(r.ship_islands.at(0), glider.ship_islands[0]) << code;
    }
}

TEST(CaInitIslands, SplitDebris)
{
    // A glider (moving +1, +1 every 4 steps) leaving a block behind.
    auto away = split_debris(life, picture({
        "11......",
        "11......",
        "........",
        "........",
        ".....1..",
        "......1.",
        "....111."}));
    ASSERT_TRUE(away);
    EXPECT_EQ(away->parts, 2u);
    EXPECT_EQ(away->debris_cells, 4u);
    ASSERT_EQ(away->ships.size(), 1u);
    EXPECT_EQ(away->ships[0].period, 4u);
    EXPECT_EQ(away->ships[0].dx, 1);
    EXPECT_EQ(away->ships[0].dy, 1);
    EXPECT_EQ(away->ships[0].island, canonical(island("B0:3x3:010/001/111")));

    // The glider heading into the block.
    EXPECT_FALSE(split_debris(life, picture({
        ".1......",
        "..1.....",
        "111.....",
        "........",
        "........",
        "......11",
        "......11"})));

    // Two gliders flying apart: two ships, no debris.
    auto two = split_debris(life, picture({
        "111.....",
        "1.......",
        ".1......",
        "........",
        "........",
        "......1.",
        ".......1",
        ".....111"}));
    ASSERT_TRUE(two);
    EXPECT_EQ(two->ships.size(), 2u);
    EXPECT_EQ(two->debris_cells, 0u);
    EXPECT_EQ(two->ships[0].island, two->ships[1].island);

    // A blinker beside a block: apart forever, but no ship.
    EXPECT_FALSE(split_debris(life, picture({"11.....", "11..111"})));
    // One part only.
    EXPECT_FALSE(split_debris(life, picture({"11", "11"})));
}

TEST(CaInitIslands, SplitKeepsLooseShipsWhole)
{
    // A ship of period 37 (shift 7 in y) whose pieces are 3 or more cells apart
    // for up to 6 steps (islands-5s run 19237062): at step 39 it is in two
    // halves. Two copies side by side, 20 cells apart: the split merges each
    // copy's halves back and finds two whole ships.
    auto rule = parse_rule_code("5s:3201220003004020-224-20-4011-21221230");
    auto is = island("B2:2x2:11/22", 5);
    auto alone = pre_run_one(rule, "B2:2x2:11/22");
    ASSERT_EQ(alone.outcome, Outcome::Spaceship);
    ASSERT_EQ(alone.period, 37u);
    auto f = evolve(rule, is, 39);
    auto both = Frame{.background = f.background, .width = f.width + 20, .height = f.height};
    both.offsets.assign(size_t{both.width} * both.height, 0);
    for (uint32_t y=0; y<f.height; ++y)
        for (uint32_t x=0; x<f.width; ++x)
        {
            auto o = f.offsets[size_t(y) * f.width + x];
            both.offsets[size_t(y) * both.width + x] = o;
            both.offsets[size_t(y) * both.width + x + 20] = o;
        }
    auto split = split_debris(rule, both);
    ASSERT_TRUE(split);
    EXPECT_EQ(split->parts, 2u);
    ASSERT_EQ(split->ships.size(), 2u);
    for (const auto& ship : split->ships)
    {
        EXPECT_EQ(ship.period, 37u);
        EXPECT_EQ(std::abs(ship.dx) + std::abs(ship.dy), 7);
        EXPECT_EQ(ship.island, alone.ship_islands.at(0));
    }
}

TEST(CaInitIslands, SpaceshipDebris)
{
    // Runs 39823 and 39915 of islands-examples (A3): ships that leave still debris.
    auto rule = parse_rule_code("4n:000000001033300300310----");
    auto worm = pre_run_one(rule, "B3:2x2:11/22");
    EXPECT_EQ(worm.outcome, Outcome::SpaceshipDebris);
    EXPECT_EQ(worm.period, 6u);
    EXPECT_EQ(std::abs(worm.dx) + std::abs(worm.dy), 6);
    EXPECT_EQ(worm.ships, 1u);
    EXPECT_EQ(worm.ship_islands.size(), 1u);
    EXPECT_EQ(worm.debris_cells, 2u);
    EXPECT_TRUE(kept(Profile{}, worm));

    auto ship = pre_run_one(rule, "B3:4x1:1022");
    EXPECT_EQ(ship.outcome, Outcome::SpaceshipDebris);
    EXPECT_EQ(ship.period, 21u);
    EXPECT_EQ(std::abs(ship.dx) + std::abs(ship.dy), 21);
    EXPECT_EQ(ship.debris_cells, 4u);
    // The extracted ship, run alone, is a spaceship of its own.
    ASSERT_EQ(ship.ship_islands.size(), 1u);
    auto clean = pre_run(rule, std::vector{ship.ship_islands[0]}).front();
    EXPECT_EQ(clean.outcome, Outcome::Spaceship);
    EXPECT_EQ(clean.period, 21u);
    EXPECT_EQ(clean.ship_islands.at(0), ship.ship_islands[0]);

    // Without the analysis: the outcomes of A3.
    EXPECT_EQ(pre_run_one(rule, "B3:4x1:1022", {.debris_steps = 0}).outcome,
              Outcome::GrowsLine);
}
