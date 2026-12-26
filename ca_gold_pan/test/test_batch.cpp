/** @file
 * @brief Tests of batch runs.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca_gold_pan/batch.hpp"

#include "ca/dull.hpp"
#include "ca/metrics/basic.hpp"
#include "ca/metrics/metric.hpp"
#include "ca/run.hpp"
#include "ca/sum_rule.hpp"

#include <gtest/gtest.h>

#include <algorithm>
#include <cmath>
#include <cstring>
#include <filesystem>
#include <format>
#include <fstream>
#include <set>
#include <sstream>
#include <string>


namespace fs = std::filesystem;
using namespace ca_gold_pan;

namespace {

auto preset(std::string_view name) -> std::string
{
    auto in = std::ifstream{
        fs::path{CA_GOLD_PAN_RECIPES_DIR} / (std::string{name} + ".gc")};
    auto ss = std::stringstream{};
    ss << in.rdbuf();
    return ss.str();
}

auto all_metrics() -> std::vector<std::string>
{
    auto names = ca::metrics::metric_names();
    return {names.begin(), names.end()};
}

// Three-state rules with count_self = false: 17 entries each.
auto rules() -> std::vector<ca::State>
{
    constexpr auto N = ca::NoChange;
    auto result = std::vector<ca::State>{
        0, 1, 2, N, 1, 0, 0, 2, 2, 1, 0, N, N, 0, 1, 2, 0,
        0, 0, N, 1, 2, 2, 1, 0, 0, 0, 1, 2, N, N, 0, 0, 1,
        N, 0, 1, 2, 0, 1, 2, 0, 1, 2, 0, 1, 2, 0, 1, 2, 0};
    return result;
}

auto spec() -> BatchSpec
{
    return {
        .state_count = 3,
        .count_self = false,
        .size = {32, 24},
        .steps = 60,
        .time_bins = 6,
        .metrics = all_metrics(),
        .recipes = {preset("fill-uniform"), preset("pixel-1")}
    };
}

struct Runs final
{
    std::vector<ca::State> rules;
    std::vector<uint32_t> recipe_index;
    std::vector<uint64_t> seeds;

    auto batch_runs() const -> BatchRuns
    { return {rules, recipe_index, seeds}; }
};

// Every rule from every recipe with seeds 1 and 2: 12 runs.
auto make_runs() -> Runs
{
    auto result = Runs{};
    auto table = rules();
    for (size_t r=0; r<3; ++r)
        for (uint32_t recipe=0; recipe<2; ++recipe)
            for (uint64_t seed=1; seed<=2; ++seed)
            {
                result.rules.insert(
                    result.rules.end(),
                    table.begin() + static_cast<ptrdiff_t>(r * 17),
                    table.begin() + static_cast<ptrdiff_t>((r + 1) * 17));
                result.recipe_index.push_back(recipe);
                result.seeds.push_back(seed);
            }
    return result;
}

auto init_spec(uint32_t recipe) -> ca::InitSpec
{
    if (recipe == 0)
        return {.region = ca::InitRegion::Whole, .weights = {1, 1, 1}};
    return {.region = ca::InitRegion::Square, .radius = 0, .weights = {0, 1}};
}

auto column(const std::vector<Column>& columns, std::string_view name)
    -> const Column&
{
    auto it = std::ranges::find(columns, name, &Column::name);
    if (it == columns.end())
        throw std::runtime_error(std::format("no column {}", name));
    return *it;
}

// The record of run i, rebuilt from the columns (all but init_hash and
// dull_test).
auto record_of(const std::vector<Column>& columns, size_t i) -> ca::Record
{
    auto record = ca::Record{};
    for (const auto& c : columns)
    {
        if (c.name == "init_hash" || c.name == DullTestColumn)
            continue;
        if (const auto* ints = std::get_if<std::vector<int64_t>>(&c.data))
            record.set(c.name, (*ints)[i]);
        else if (const auto* reals = std::get_if<std::vector<double>>(&c.data))
        {
            if (c.length == 0)
                record.set(c.name, (*reals)[i]);
            else
                record.set(c.name, std::vector<double>(
                    reals->begin() + static_cast<ptrdiff_t>(i * c.length),
                    reals->begin() + static_cast<ptrdiff_t>((i + 1) * c.length)));
        }
    }
    return record;
}

} // anonymous namespace


TEST(CaGoldPan_Batch, MatchesSingleRuns)
{
    auto s = spec();
    auto runs = make_runs();
    auto columns = run_batch(s, runs.batch_runs(), {.thread_count = 3});
    ASSERT_FALSE(columns.empty());
    EXPECT_EQ(columns[0].name, "init_hash");

    auto count = runs.seeds.size();
    for (size_t i=0; i<count; ++i)
    {
        SCOPED_TRACE(i);
        auto rule = ca::SumRule{.state_count = 3, .count_self = false};
        rule.map9.assign(
            runs.rules.begin() + static_cast<ptrdiff_t>(i * 17),
            runs.rules.begin() + static_cast<ptrdiff_t>((i + 1) * 17));
        auto run_spec = ca::RunSpec{
            .rule = rule,
            .init = init_spec(runs.recipe_index[i]),
            .seed = runs.seeds[i],
            .size = s.size,
            .steps = s.steps,
            .time_bins = s.time_bins
        };
        auto initial = std::vector<ca::State>(s.size.cell_count());
        ca::generate_initial_state(initial, s.size, run_spec.init, run_spec.seed);
        EXPECT_EQ(std::get<std::vector<uint64_t>>(columns[0].data)[i],
                  ca::metrics::frame_hash(initial));

        auto metrics = std::vector<ca::metrics::MetricPtr>{};
        for (const auto& name : s.metrics)
            metrics.push_back(ca::metrics::make_metric(name));
        ca::run(run_spec, metrics);
        auto record = ca::Record{};
        for (const auto& m : metrics)
            m->finish(record);

        ASSERT_EQ(record.columns().size() + 1, columns.size());
        for (const auto& [name, value] : record.columns())
        {
            SCOPED_TRACE(name);
            const auto& c = column(columns, name);
            std::visit(
                [&]<typename T>(const T& v)
                {
                    if constexpr (std::same_as<T, int64_t>)
                        EXPECT_EQ(std::get<std::vector<int64_t>>(c.data)[i], v);
                    else if constexpr (std::same_as<T, double>)
                    {
                        auto got = std::get<std::vector<double>>(c.data)[i];
                        if (std::isnan(v))
                        {
                            EXPECT_TRUE(std::isnan(got));
                        }
                        else
                        {
                            EXPECT_EQ(got, v);
                        }
                    }
                    else if constexpr (std::same_as<T, std::vector<double>>)
                    {
                        ASSERT_EQ(c.length, v.size());
                        const auto& data = std::get<std::vector<double>>(c.data);
                        for (size_t k=0; k<v.size(); ++k)
                        {
                            if (!std::isnan(v[k]))
                            {
                                EXPECT_EQ(data[i * c.length + k], v[k]);
                            }
                        }
                    }
                    else
                        FAIL() << "unexpected text column";
                },
                value);
        }
    }
}

TEST(CaGoldPan_Batch, IndependentOfThreadsAndSplit)
{
    auto s = spec();
    auto runs = make_runs();
    auto one = run_batch(s, runs.batch_runs(), {.thread_count = 1});
    auto many = run_batch(s, runs.batch_runs(), {.thread_count = 5});

    auto same = [](const std::vector<Column>& a, const std::vector<Column>& b)
    {
        ASSERT_EQ(a.size(), b.size());
        for (size_t c=0; c<a.size(); ++c)
        {
            EXPECT_EQ(a[c].name, b[c].name);
            EXPECT_EQ(a[c].length, b[c].length);
            // Compare bit patterns: NaN != NaN.
            std::visit(
                [&]<typename T>(const std::vector<T>& x)
                {
                    const auto& y = std::get<std::vector<T>>(b[c].data);
                    ASSERT_EQ(x.size(), y.size());
                    EXPECT_EQ(0, std::memcmp(x.data(), y.data(), x.size() * sizeof(T)))
                        << a[c].name;
                },
                a[c].data);
        }
    };
    same(one, many);

    // The second half on its own gives the second half of the columns.
    auto half = runs.seeds.size() / 2;
    auto second = BatchRuns{
        .rules = std::span{runs.rules}.subspan(half * 17),
        .recipe_index = std::span{runs.recipe_index}.subspan(half),
        .seeds = std::span{runs.seeds}.subspan(half)};
    auto part = run_batch(s, second, {.thread_count = 2});
    ASSERT_EQ(part.size(), one.size());
    for (size_t c=0; c<one.size(); ++c)
    {
        auto per_run = std::max<size_t>(one[c].length, 1);
        std::visit(
            [&]<typename T>(const std::vector<T>& x)
            {
                const auto& y = std::get<std::vector<T>>(part[c].data);
                ASSERT_EQ(y.size(), x.size() / 2);
                EXPECT_EQ(0, std::memcmp(
                    x.data() + half * per_run, y.data(), y.size() * sizeof(T)))
                    << one[c].name;
            },
            one[c].data);
    }
}

TEST(CaGoldPan_Batch, Errors)
{
    auto runs = make_runs();
    auto expect_invalid = [&](const BatchSpec& s, const BatchRuns& r)
    { EXPECT_THROW(run_batch(s, r), std::invalid_argument); };

    auto s = spec();
    s.metrics.push_back("no_such_metric");
    expect_invalid(s, runs.batch_runs());

    s = spec();
    s.time_bins = s.steps + 1;
    expect_invalid(s, runs.batch_runs());

    // A rule entry that is not a state.
    auto bad = runs;
    bad.rules[5] = 3;
    expect_invalid(spec(), bad.batch_runs());

    // A recipe index out of range.
    bad = runs;
    bad.recipe_index[0] = 2;
    expect_invalid(spec(), bad.batch_runs());

    // Rules of the wrong length.
    bad = runs;
    bad.rules.pop_back();
    expect_invalid(spec(), bad.batch_runs());

    // A recipe not applicable to the state count (outer state 1 of 1 state
    // is fine for 3 states, so use weights for 4 states).
    s = spec();
    s.recipes[0] =
        "graph:\n"
        "  nodes:\n"
        "    - {name: initial_state, type: ca_initial_state}\n"
        "  edges: []\n"
        "  inputs:\n"
        "    - {name: spec, type: CaInitSpec, value: {region: whole, radius: 0, "
        "outer_state: 0, weights: [1, 1, 1, 1]}, destinations: [initial_state.spec]}\n"
        "    - {name: seed, type: U64, value: 0, destinations: [initial_state.seed]}\n"
        "    - {name: size, type: UintSize, value: {width: 8, height: 8}, "
        "destinations: [initial_state.size]}\n"
        "    - {name: state_count, type: U8, value: 2, "
        "destinations: [initial_state.state_count]}\n";
    expect_invalid(s, runs.batch_runs());
}

TEST(CaGoldPan_Batch, NonDeterministicRecipe)
{
    // random_image draws from std::random_device.
    auto s = spec();
    s.recipes[0] =
        "graph:\n"
        "  nodes:\n"
        "    - {name: initial_state, type: random_image}\n"
        "  edges: []\n"
        "  inputs:\n"
        "    - {name: seed, type: U64, value: 0, destinations: []}\n"
        "    - {name: size, type: UintSize, value: {width: 8, height: 8}, "
        "destinations: [initial_state.size]}\n"
        "    - {name: state_count, type: U8, value: 2, "
        "destinations: [initial_state.range_size]}\n";
    auto runs = make_runs();
    EXPECT_THROW(run_batch(s, runs.batch_runs()), std::invalid_argument);
}

TEST(CaGoldPan_Batch, Cancel)
{
    auto source = std::stop_source{};
    source.request_stop();
    auto runs = make_runs();
    EXPECT_THROW(
        run_batch(spec(), runs.batch_runs(), {.stop = source.get_token()}),
        BatchCancelled);
}

TEST(CaGoldPan_Batch, DropTests)
{
    auto s = spec();
    auto runs = make_runs();
    auto plain = run_batch(s, runs.batch_runs());
    s.drop_tests = {"vanished", "chaotic"};
    auto columns = run_batch(s, runs.batch_runs(), {.thread_count = 2});

    // The same columns, and dull_test last.
    ASSERT_EQ(columns.size(), plain.size() + 1);
    EXPECT_EQ(columns.back().name, DullTestColumn);
    EXPECT_EQ(columns.back().length, 0);
    for (size_t c=0; c<plain.size(); ++c)
        EXPECT_EQ(columns[c].name, plain[c].name);

    // The first test that calls the run dull, or -1.
    const auto& dull = std::get<std::vector<int64_t>>(columns.back().data);
    auto info = ca::metrics::RunInfo{
        .size = s.size, .state_count = s.state_count, .step_count = s.steps,
        .time_bins = s.time_bins};
    auto seen = std::set<int64_t>{};
    for (size_t i=0; i<runs.seeds.size(); ++i)
    {
        auto record = record_of(columns, i);
        auto expected = ca::dull::is_dull("vanished", record, info) ? 0
                      : ca::dull::is_dull("chaotic", record, info) ? 1
                      : -1;
        EXPECT_EQ(dull[i], expected) << "run " << i;
        seen.insert(dull[i]);
    }
    // These runs are short and small: each is vanished or chaotic.
    EXPECT_TRUE(seen.contains(0));
    EXPECT_TRUE(seen.contains(1));

    // Unknown tests and missing metrics are refused before running.
    s.drop_tests = {"boring"};
    EXPECT_THROW(run_batch(s, runs.batch_runs()), std::invalid_argument);
    s.drop_tests = {"chaotic"};
    s.metrics = {"activity", "state_entropy", "global_cycle"};
    EXPECT_THROW(run_batch(s, runs.batch_runs()), std::invalid_argument);
}

TEST(CaGoldPan_Batch, Lookahead)
{
    auto s = spec();
    auto runs = make_runs();
    s.drop_tests = {"vanished"};
    auto once = run_batch(s, runs.batch_runs());
    s.lookahead = true;
    auto judged = run_batch(s, runs.batch_runs(), {.thread_count = 2});

    // The columns the drop test reads, measured alone.
    auto j = spec();
    j.metrics.clear();
    for (auto m : ca::dull::required_metrics("vanished"))
        j.metrics.emplace_back(m);
    auto alone = run_batch(j, runs.batch_runs());

    ASSERT_EQ(judged.size(), once.size());
    const auto& dull = std::get<std::vector<int64_t>>(column(judged, DullTestColumn).data);
    EXPECT_EQ(dull, std::get<std::vector<int64_t>>(column(once, DullTestColumn).data));
    auto kept = std::ranges::count(dull, -1);
    EXPECT_GT(kept, 0);
    EXPECT_LT(kept, static_cast<ptrdiff_t>(dull.size()));

    auto same = [](double a, double b) { return a == b || (std::isnan(a) && std::isnan(b)); };
    for (size_t c=0; c<once.size(); ++c)
    {
        const auto& a = once[c];
        const auto& b = judged[c];
        ASSERT_EQ(a.name, b.name);
        ASSERT_EQ(a.length, b.length);
        ASSERT_EQ(a.data.index(), b.data.index());
        auto measured_alone = std::ranges::find(alone, a.name, &Column::name) != alone.end();
        auto width = std::max<size_t>(a.length, 1);
        for (size_t i=0; i<dull.size(); ++i)
        {
            // Rows of kept runs are complete; rows of dull runs have the columns
            // of the drop test's metrics (and init_hash, dull_test).
            if (dull[i] >= 0 && !measured_alone && a.name != DullTestColumn)
                continue;
            for (size_t k=i*width; k<(i+1)*width; ++k)
                std::visit(
                    [&]<typename T>(const std::vector<T>& va)
                    {
                        const auto& vb = std::get<std::vector<T>>(b.data);
                        if constexpr (std::same_as<T, double>)
                            EXPECT_TRUE(same(va[k], vb[k])) << a.name << " run " << i;
                        else
                            EXPECT_EQ(va[k], vb[k]) << a.name << " run " << i;
                    },
                    a.data);
        }
    }

    // Every run dull: the columns keep their shapes.
    s.drop_tests = {"vanished", "chaotic"};
    auto all_dull = run_batch(s, runs.batch_runs());
    s.lookahead = false;
    auto all_once = run_batch(s, runs.batch_runs());
    ASSERT_EQ(all_dull.size(), all_once.size());
    for (size_t c=0; c<all_once.size(); ++c)
    {
        EXPECT_EQ(all_dull[c].name, all_once[c].name);
        EXPECT_EQ(all_dull[c].length, all_once[c].length);
        EXPECT_EQ(all_dull[c].data.index(), all_once[c].data.index());
    }
    EXPECT_EQ(std::get<std::vector<int64_t>>(all_dull.back().data),
              std::get<std::vector<int64_t>>(all_once.back().data));
}

TEST(CaGoldPan_Batch, DullStops)
{
    auto s = spec();
    s.steps = 320;
    s.time_bins = 16;
    auto runs = make_runs();
    s.drop_tests = {"vanished", "chaotic"};
    auto full = run_batch(s, runs.batch_runs());
    // The chaotic stop with the drop test's own thresholds (allowed: not looser).
    auto at_bin = 4;
    auto bins = 3;
    s.dull_stops = {"vanished", {"chaotic", {{"corr", 0.2}, {"memory", 0.1}}}};
    for (auto lookahead : {false, true})
    {
        s.lookahead = lookahead;
        auto stopped = run_batch(s, runs.batch_runs(), {.thread_count = 2});
        ASSERT_EQ(stopped.size(), full.size() + 1);
        EXPECT_EQ(stopped.back().name, DullStepColumn);
        const auto& step = std::get<std::vector<int64_t>>(stopped.back().data);
        const auto& test = std::get<std::vector<int64_t>>(column(stopped, DullTestColumn).data);
        const auto& full_test = std::get<std::vector<int64_t>>(column(full, DullTestColumn).data);

        auto info = ca::metrics::RunInfo{
            .size = s.size, .state_count = s.state_count, .step_count = s.steps,
            .time_bins = s.time_bins};
        auto end = static_cast<int64_t>(s.steps * (at_bin + 1) / s.time_bins);
        auto seen = std::set<int64_t>{};
        for (size_t i=0; i<runs.seeds.size(); ++i)
        {
            // The verdict is the full test's, except for a chaotic stop (a forecast).
            if (step[i] < 0 || test[i] == 0)
            {
                EXPECT_EQ(test[i], full_test[i]) << "run " << i;
            }
            auto record = record_of(full, i);
            auto start = std::get<int64_t>(*record.find("cycle_start"));
            auto period = std::get<int64_t>(*record.find("cycle_period"));
            if (start >= 0 && start + period > end)
                record.set("cycle_start", int64_t{-1});     // no cycle yet at the stop
            auto chaos = ca::dull::chaotic_over_bins(
                "chaotic", record, info, static_cast<size_t>(at_bin + 1 - bins),
                static_cast<size_t>(bins));
            if (chaos)
            {
                EXPECT_EQ(step[i], end) << "run " << i;
            }
            else if (step[i] >= 0)
            {
                EXPECT_EQ(test[i], 0) << "run " << i << " stopped, not vanished";
            }
            if (step[i] >= 0)
                seen.insert(test[i]);
        }
        EXPECT_TRUE(seen.contains(0)) << "no vanished stop";
        EXPECT_TRUE(seen.contains(1)) << "no chaotic stop";
    }

    // Stops are validated before running.
    s.dull_stops = {"chaotic"};
    s.drop_tests = {"vanished"};
    EXPECT_THROW(run_batch(s, runs.batch_runs()), std::invalid_argument);
    s.drop_tests = {"vanished", {"chaotic", {{"memory", 0.01}}}};
    EXPECT_THROW(run_batch(s, runs.batch_runs()), std::invalid_argument);
}
