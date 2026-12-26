/** @file
 * @brief Tests for ca::run and the basic metrics.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/cycle_replay.hpp"
#include "ca/metrics/basic.hpp"
#include "ca/run.hpp"

#include <gtest/gtest.h>

#include <random>


namespace {

auto life_rule() -> ca::SumRule
{
    return {
        .state_count = 2,
        .count_self = false,
        .map9 = {0, 0, ca::NoChange, 1, 0, 0, 0, 0, 0}
    };
}

auto make_metrics() -> std::vector<ca::metrics::MetricPtr>
{
    auto result = std::vector<ca::metrics::MetricPtr>{};
    for (auto name : ca::metrics::metric_names())
        result.push_back(ca::metrics::make_metric(name));
    return result;
}

auto run(const ca::RunSpec& spec) -> ca::Record
{
    auto metrics = make_metrics();
    ca::run(spec, metrics);
    auto record = ca::Record{};
    for (const auto& m : metrics)
        m->finish(record);
    return record;
}

template <typename T>
auto get(const ca::Record& r, std::string_view name) -> T
{
    const auto* v = r.find(name);
    if (!v)
        throw std::runtime_error(std::string{"missing column "} + std::string{name});
    return std::get<T>(*v);
}

} // anonymous namespace


TEST(Ca_Run, Deterministic)
{
    auto spec = ca::RunSpec{
        .rule = life_rule(),
        .init = {.weights = {2, 1}},
        .seed = 3,
        .size = {32, 24},
        .steps = 100
    };
    auto metrics = make_metrics();
    auto a = ca::run(spec, metrics);
    auto b = ca::run(spec, metrics);
    EXPECT_EQ(a, b);
    EXPECT_EQ(ca::to_json(run(spec)), ca::to_json(run(spec)));

    spec.seed = 4;
    EXPECT_NE(ca::run(spec, metrics), a);
}

TEST(Ca_Run, FromInitialState)
{
    auto spec = ca::RunSpec{
        .rule = life_rule(),
        .init = {.weights = {2, 1}},
        .seed = 3,
        .size = {32, 24},
        .steps = 100
    };
    auto initial = std::vector<ca::State>(spec.size.cell_count());
    ca::generate_initial_state(initial, spec.size, spec.init, spec.seed);

    // Same frames and metrics as the run generating the same initial state.
    auto a = make_metrics();
    auto b = make_metrics();
    EXPECT_EQ(ca::run(spec, a), ca::run(spec, initial, b));
    auto ra = ca::Record{};
    auto rb = ca::Record{};
    for (const auto& m : a)
        m->finish(ra);
    for (const auto& m : b)
        m->finish(rb);
    EXPECT_EQ(ca::to_json(ra), ca::to_json(rb));

    // spec.init is ignored.
    spec.init.weights = {1, 1, 1};
    EXPECT_NO_THROW(ca::run(spec, initial, {}));

    // Wrong size or a state out of range.
    initial.pop_back();
    EXPECT_THROW(ca::run(spec, initial, {}), std::invalid_argument);
    initial.push_back(2);
    EXPECT_THROW(ca::run(spec, initial, {}), std::invalid_argument);
}

TEST(Ca_Run, ObserverSeesAllFrames)
{
    auto spec = ca::RunSpec{
        .rule = life_rule(),
        .init = {.weights = {1, 1}},
        .size = {8, 8},
        .steps = 10,
        .time_bins = 2
    };
    auto frames = std::vector<uint32_t>{};
    auto last = ca::run(spec, {}, [&](uint32_t t, std::span<const ca::State>)
    { frames.push_back(t); });
    EXPECT_EQ(frames.size(), 11);
    EXPECT_EQ(frames.front(), 0);
    EXPECT_EQ(frames.back(), 10);
    EXPECT_EQ(last.size(), 64);
}

TEST(Ca_Run, FrozenAndOscillating)
{
    // All-zero rule: everything dies on step 1, then stays.
    auto spec = ca::RunSpec{
        .rule = {.state_count = 2, .map9 = std::vector<ca::State>(9, 0)},
        .init = {.weights = {1, 1}},
        .seed = 1,
        .size = {16, 16},
        .steps = 24,
        .time_bins = 4
    };
    auto r = run(spec);
    EXPECT_EQ(get<int64_t>(r, "cycle_period"), 1);
    EXPECT_EQ(get<int64_t>(r, "cycle_start"), 1);
    EXPECT_EQ(get<double>(r, "activity_last"), 0);
    EXPECT_EQ(get<double>(r, "state_entropy_final"), 0);
    EXPECT_EQ(get<double>(r, "dominant_state_frac_final"), 1);
    for (auto v : get<std::vector<double>>(r, "state_sumsq"))
        EXPECT_EQ(v, 1);
    auto activity = get<std::vector<double>>(r, "activity");
    ASSERT_EQ(activity.size(), 4);
    EXPECT_GT(activity[0], 0);
    EXPECT_EQ(activity[1], 0);

    // Inverting rule: every cell flips every step, period 2 from the start.
    spec.rule = {
        .state_count = 2,
        .count_self = true,
        .map9 = {1, 1, 1, 1, 1, 0, 0, 0, 0, 0}
    };
    spec.init = {.weights = {1}};   // all zeros
    r = run(spec);
    EXPECT_EQ(get<int64_t>(r, "cycle_period"), 2);
    EXPECT_EQ(get<int64_t>(r, "cycle_start"), 0);
    EXPECT_EQ(get<double>(r, "activity_mean"), 1);
    EXPECT_EQ(get<double>(r, "state_entropy_final"), 0);
    for (auto v : get<std::vector<double>>(r, "state_entropy"))
        EXPECT_EQ(v, 1);    // each bin has 3 frames of 0s and 3 of 1s
}

TEST(Ca_Run, NoCycle)
{
    // A single pixel growing in a filler-like rule (state 1 when exactly one
    // neighbor is 1, else unchanged) doesn't repeat within 20 steps.
    auto spec = ca::RunSpec{
        .rule = {
            .state_count = 2,
            .map9 = {ca::NoChange, 1, ca::NoChange, ca::NoChange,
                     ca::NoChange, ca::NoChange, ca::NoChange, ca::NoChange,
                     ca::NoChange}
        },
        .init = {.region = ca::InitRegion::Square, .weights = {0, 1}},
        .size = {64, 64},
        .steps = 20
    };
    auto r = run(spec);
    EXPECT_EQ(get<int64_t>(r, "cycle_period"), 0);
    EXPECT_EQ(get<int64_t>(r, "cycle_start"), -1);
    EXPECT_GT(get<double>(r, "activity_last"), 0);
}

TEST(Ca_Run, Errors)
{
    auto spec = ca::RunSpec{.rule = life_rule(), .steps = 0};
    EXPECT_THROW(ca::run(spec, {}), std::invalid_argument);
    spec.steps = 4;
    spec.time_bins = 5;
    EXPECT_THROW(ca::run(spec, {}), std::invalid_argument);
    spec.time_bins = 4;
    spec.init.weights = {1, 1, 1};
    EXPECT_THROW(ca::run(spec, {}), std::invalid_argument);
}

TEST(Ca_Metrics, Registry)
{
    for (auto name : ca::metrics::metric_names())
        EXPECT_NE(ca::metrics::make_metric(name), nullptr);
    EXPECT_THROW(ca::metrics::make_metric("nonexistent"), std::invalid_argument);
}

TEST(Ca_Metrics, FrameHash)
{
    auto a = std::vector<ca::State>{0, 1, 0, 1};
    auto b = std::vector<ca::State>{1, 0, 0, 1};
    EXPECT_EQ(ca::metrics::frame_hash(a), ca::metrics::frame_hash(a));
    EXPECT_NE(ca::metrics::frame_hash(a), ca::metrics::frame_hash(b));
}

TEST(Ca_Metrics, StateSumsq)
{
    // Two bins: shares (3/4, 1/4), then (1/2, 1/2); the final frame alone.
    auto info = ca::metrics::RunInfo{
        .size = {2, 2}, .state_count = 2, .step_count = 2, .time_bins = 2};
    auto c = ca::metrics::StateEntropyCounters{
        .bin_histograms = {3, 1, 2, 2}, .final_histogram = {2, 2}};
    auto r = ca::Record{};
    ca::metrics::finalize(c, info, r);
    EXPECT_EQ(get<std::vector<double>>(r, "state_sumsq"),
              (std::vector<double>{0.625, 0.5}));
}

// ---- replaying cycles (vibes/000011, milestone 2)

TEST(Ca_CycleReplay, FindsAndReplaysACycle)
{
    // Frames: t for t < 5, then 5, 6, 7, 5, 6, 7, ... (period 3 from frame 5).
    auto value = [](uint32_t t) -> ca::State
    { return static_cast<ca::State>(t < 5 ? t : 5 + (t - 5) % 3); };
    auto frame = [&](uint32_t t) { return std::vector<ca::State>(6, value(t)); };

    auto replay = ca::CycleReplay{6};
    EXPECT_EQ(replay.max_period(), 64);
    replay.start(frame(0));
    auto t = uint32_t{1};
    while (!replay.add(t, frame(t)))
        ++t;
    EXPECT_EQ(replay.period(), 3);
    EXPECT_EQ(replay.found_at(), t);
    EXPECT_LE(t, 5 + 64 + 3);
    for (auto s=replay.found_at() - replay.period(); s<300; ++s)
        EXPECT_EQ(replay.frame(s)[0], value(s)) << s;
}

TEST(Ca_CycleReplay, ProbesAgainAndLimits)
{
    // A cycle of period 10 starting at frame 100: found after the probe moved on.
    auto value = [](uint32_t t) -> ca::State
    { return static_cast<ca::State>(t < 100 ? t % 200 : 100 + (t - 100) % 10); };
    auto replay = ca::CycleReplay{1};
    replay.start(std::vector<ca::State>{value(0)});
    auto t = uint32_t{1};
    while (!replay.add(t, std::vector<ca::State>{value(t)}))
        ++t;
    EXPECT_EQ(replay.period(), 10);
    for (auto s=t; s<t + 50; ++s)
        EXPECT_EQ(replay.frame(s)[0], value(s));

    // Off, or too big a field: never finds anything.
    auto off = ca::CycleReplay{4, false};
    off.start(std::vector<ca::State>(4));
    EXPECT_FALSE(off.add(1, std::vector<ca::State>(4)));
    EXPECT_EQ(off.max_period(), 0);
    EXPECT_EQ(ca::CycleReplay{ca::CycleReplay::MaxBytes + 1}.max_period(), 0);
    EXPECT_EQ(ca::CycleReplay{ca::CycleReplay::MaxBytes / 3}.max_period(), 3);
}

TEST(Ca_Run, ReplayingCyclesChangesNothing)
{
    // Random rules, mostly sparse initial states: many runs end in a cycle (still,
    // blank or oscillating), some don't. Records and final frames must be equal
    // with and without replay.
    auto rng = std::mt19937{12345};
    auto cycled = 0, runs = 0;
    for (uint8_t n=2; n<=5; ++n)
        for (auto count_self : {false, true})
            for (int k=0; k<12; ++k)
            {
                auto rule = ca::SumRule{.state_count = n, .count_self = count_self};
                rule.map9.resize(ca::required_map_size(n, count_self, 9));
                for (auto& v : rule.map9)
                {
                    auto r = rng() % (n + 2u);
                    v = r >= n ? ca::NoChange : static_cast<ca::State>(r);
                }
                auto weights = std::vector<uint32_t>(n, 1);
                weights[0] = k % 3 == 0 ? 1 : 60;
                auto spec = ca::RunSpec{
                    .rule = rule, .init = {.weights = weights}, .seed = rng(),
                    .size = {24, 20}, .steps = 300, .time_bins = 7};

                auto on = make_metrics(), off = make_metrics();
                auto last_on = ca::run(spec, on);
                spec.replay_cycles = false;
                auto last_off = ca::run(spec, off);
                EXPECT_EQ(last_on, last_off);
                auto ron = ca::Record{}, roff = ca::Record{};
                for (const auto& m : on)
                    m->finish(ron);
                for (const auto& m : off)
                    m->finish(roff);
                EXPECT_EQ(ca::to_json(ron), ca::to_json(roff));
                ++runs;
                cycled += get<int64_t>(roff, "cycle_period") > 0;
            }
    // Both kinds were covered.
    EXPECT_GT(cycled, runs / 5);
    EXPECT_LT(cycled, runs);
}

TEST(Ca_Run, ReplayFeedsObserversTheSameFrames)
{
    auto spec = ca::RunSpec{
        .rule = {.state_count = 2, .map9 = {0, 0, ca::NoChange, 1, 0, 0, 0, 0, 0}},
        .init = {.weights = {5, 1}}, .seed = 7, .size = {16, 16}, .steps = 400,
        .time_bins = 4};
    auto frames = [&](bool replay)
    {
        spec.replay_cycles = replay;
        auto result = std::vector<std::vector<ca::State>>{};
        ca::run(spec, {}, [&](uint32_t, std::span<const ca::State> f)
        { result.emplace_back(f.begin(), f.end()); });
        return result;
    };
    EXPECT_EQ(frames(true), frames(false));
}
