/** @file
 * @brief Batch runs: many runs sharing state count, size and protocol, with
 * results as columns.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca_gold_pan/batch.hpp"

#include "ca_gold_pan/parallel.hpp"
#include "ca_gold_pan/recipe.hpp"

#include "ca/dull.hpp"
#include "ca/metrics/basic.hpp"
#include "ca/metrics/metric.hpp"
#include "ca/record.hpp"
#include "ca/run.hpp"
#include "ca/sum_rule.hpp"

#include <algorithm>
#include <format>
#include <limits>
#include <optional>


namespace ca_gold_pan {

namespace {

[[noreturn]] auto fail(std::string_view message) -> void
{
    throw std::invalid_argument(std::format("run_batch: {}", message));
}

auto validate(const BatchSpec& spec, const BatchRuns& runs, size_t map_size)
    -> size_t
{
    if (spec.state_count < 2)
        fail("state_count must be at least 2");
    if (spec.size.width == 0 || spec.size.height == 0)
        fail("size must be positive");
    if (spec.steps == 0)
        fail("steps must be positive");
    if (spec.time_bins == 0 || spec.time_bins > spec.steps)
        fail("time_bins must be in [1, steps]");
    for (const auto& name : spec.metrics)
        ca::metrics::make_metric(name);     // throws for an unknown name
    for (const auto& test : spec.drop_tests)
    {
        ca::dull::validate(test);       // throws if unknown or with bad parameters
        for (auto metric : ca::dull::required_metrics(test.name))
            if (std::ranges::find(spec.metrics, metric) == spec.metrics.end())
                fail(std::format(
                    "drop test '{}' needs metric '{}', which the batch doesn't measure",
                    test.name, metric));
    }
    ca::dull::validate_stops(
        spec.dull_stops, spec.drop_tests, spec.metrics,
        {.size = spec.size, .state_count = spec.state_count, .step_count = spec.steps,
         .time_bins = spec.time_bins});

    auto count = runs.seeds.size();
    if (runs.recipe_index.size() != count)
        fail(std::format(
            "{} seeds but {} recipe indices", count, runs.recipe_index.size()));
    if (runs.rules.size() != count * map_size)
        fail(std::format(
            "rules must have {} rows of {} entries, got {} entries",
            count, map_size, runs.rules.size()));
    for (size_t i=0; i<runs.rules.size(); ++i)
    {
        auto v = runs.rules[i];
        if (v != ca::NoChange && v >= spec.state_count)
            fail(std::format(
                "run {}: rule entry {} is {}, not a state or NoChange ({})",
                i / map_size, i % map_size, v, ca::NoChange));
    }
    for (size_t i=0; i<count; ++i)
        if (runs.recipe_index[i] >= spec.recipes.size())
            fail(std::format(
                "run {}: recipe index {} is out of range ({} recipes)",
                i, runs.recipe_index[i], spec.recipes.size()));
    return count;
}

// Each recipe that runs use is evaluated from scratch twice for its first
// run; a recipe giving different fields is not deterministic.
auto check_recipes(const BatchSpec& spec, const BatchRuns& runs) -> void
{
    auto checked = std::vector<bool>(spec.recipes.size());
    for (size_t i=0; i<runs.seeds.size(); ++i)
    {
        auto r = runs.recipe_index[i];
        if (checked[r])
            continue;
        checked[r] = true;
        auto a = Recipe{spec.recipes[r]}.initial_state(
            spec.size, runs.seeds[i], spec.state_count);
        auto b = Recipe{spec.recipes[r]}.initial_state(
            spec.size, runs.seeds[i], spec.state_count);
        if (a != b)
            fail(std::format(
                "recipe {} is not deterministic: two evaluations with "
                "seed {} gave different fields", r, runs.seeds[i]));
    }
}

auto value_length(const ca::RecordValue& v) -> size_t
{
    if (const auto* vec = std::get_if<std::vector<double>>(&v))
        return vec->size();
    return 0;
}

// Columns being filled from records, all records having the first record's
// shape.
class ColumnBuilder final
{
public:
    explicit ColumnBuilder(size_t count) : count_{count} {}

    auto add(size_t run, uint64_t init_hash, const ca::Record& record) -> void
    {
        if (columns_.empty())
            init_columns(record);
        else if (record.columns().size() + 1 != columns_.size())
            mismatch(run, "a different number of columns");

        std::get<std::vector<uint64_t>>(columns_[0].data)[run] = init_hash;
        for (size_t c=0; const auto& [name, value] : record.columns())
        {
            auto& column = columns_[++c];
            if (name != column.name)
                mismatch(run, std::format("column '{}' instead of '{}'", name, column.name));
            if (value_length(value) != column.length)
                mismatch(run, std::format("column '{}' of another length", name));
            store(run, column, value);
        }
    }

    auto ready() const noexcept -> bool
    { return !columns_.empty(); }

    /// Starts the columns with the shape of `record` (a complete record).
    auto init(const ca::Record& record) -> void
    { init_columns(record); }

    /// Adds a record that may lack some columns (a dull run of a lookahead
    /// batch): those get NaN or 0. Needs `init()` first.
    auto add_partial(size_t run, uint64_t init_hash, const ca::Record& record) -> void
    {
        std::get<std::vector<uint64_t>>(columns_[0].data)[run] = init_hash;
        for (size_t c=1; c<columns_.size(); ++c)
        {
            auto& column = columns_[c];
            if (const auto* value = record.find(column.name))
            {
                if (value_length(*value) != column.length)
                    mismatch(run, std::format("column '{}' of another length", column.name));
                store(run, column, *value);
            }
            else
                std::visit(
                    [&]<typename T>(std::vector<T>& data)
                    {
                        auto fill = T{};
                        if constexpr (std::same_as<T, double>)
                            fill = std::numeric_limits<double>::quiet_NaN();
                        auto first = run * std::max<size_t>(column.length, 1);
                        std::fill_n(data.begin() + static_cast<ptrdiff_t>(first),
                                    std::max<size_t>(column.length, 1), fill);
                    },
                    column.data);
        }
    }

    auto take() -> std::vector<Column>
    { return std::move(columns_); }

private:
    size_t count_;
    std::vector<Column> columns_;

    auto init_columns(const ca::Record& record) -> void
    {
        columns_.push_back({
            .name = "init_hash",
            .length = 0,
            .data = std::vector<uint64_t>(count_)});
        for (const auto& [name, value] : record.columns())
        {
            auto length = value_length(value);
            auto values = count_ * std::max<size_t>(length, 1);
            auto data = std::visit(
                [&]<typename T>(const T&) -> Column::Data
                {
                    if constexpr (std::same_as<T, int64_t>)
                        return std::vector<int64_t>(values);
                    else if constexpr (std::same_as<T, double>
                                       || std::same_as<T, std::vector<double>>)
                        return std::vector<double>(values);
                    else
                        throw std::logic_error(std::format(
                            "run_batch: column '{}' holds text, which batch "
                            "results don't support", name));
                },
                value);
            columns_.push_back({.name = name, .length = length, .data = std::move(data)});
        }
    }

    [[noreturn]] auto mismatch(size_t run, std::string_view what) -> void
    {
        throw std::logic_error(std::format(
            "run_batch: the record of run {} has {} than the first record",
            run, what));
    }

    static auto store(size_t run, Column& column, const ca::RecordValue& value)
        -> void
    {
        std::visit(
            [&]<typename T>(const T& v)
            {
                if constexpr (std::same_as<T, int64_t>)
                    std::get<std::vector<int64_t>>(column.data).at(run) = v;
                else if constexpr (std::same_as<T, double>)
                    std::get<std::vector<double>>(column.data).at(run) = v;
                else if constexpr (std::same_as<T, std::vector<double>>)
                    std::ranges::copy(
                        v, std::get<std::vector<double>>(column.data).begin()
                               + static_cast<ptrdiff_t>(run * column.length));
                else
                    throw std::logic_error("run_batch: unexpected text column");
            },
            value);
    }
};

} // anonymous namespace


auto run_batch(
    const BatchSpec& spec,
    const BatchRuns& runs,
    const BatchOptions& options) -> std::vector<Column>
{
    auto map_size = ca::required_map_size(spec.state_count, spec.count_self, 9);
    auto count = validate(spec, runs, map_size);
    check_recipes(spec, runs);

    // Each worker keeps its own compiled recipes, made when first needed.
    auto workers = worker_count(options.thread_count);
    auto recipes = std::vector<std::vector<std::optional<Recipe>>>(workers);
    for (auto& r : recipes)
        r.resize(spec.recipes.size());

    // Lookahead: the indices of the metrics the drop tests read (judged
    // first) and of the others; without lookahead, all are judged at once.
    auto judged = std::vector<size_t>{};
    auto rest = std::vector<size_t>{};
    for (size_t m=0; m<spec.metrics.size(); ++m)
    {
        auto read = !spec.lookahead || std::ranges::any_of(
            spec.drop_tests, [&](const ca::dull::Test& test)
            {
                auto needed = ca::dull::required_metrics(test.name);
                return std::ranges::find(needed, spec.metrics[m]) != needed.end();
            });
        (read ? judged : rest).push_back(m);
    }
    auto lookahead = !spec.drop_tests.empty() && !rest.empty();
    if (!lookahead)
    {
        rest.clear();
        judged.resize(spec.metrics.size());
        for (size_t m=0; m<judged.size(); ++m)
            judged[m] = m;
    }

    // Records of the current chunk, moved into columns when it is done;
    // `complete[i]` is false for the record of a dull run of a lookahead
    // batch, which lacks the columns of the metrics in `rest`.
    auto records = std::vector<ca::Record>(count);
    auto complete = std::vector<char>(count, 1);
    auto init_hashes = std::vector<uint64_t>(count);
    auto columns = ColumnBuilder{count};

    auto info = ca::metrics::RunInfo{
        .size = spec.size, .state_count = spec.state_count,
        .step_count = spec.steps, .time_bins = spec.time_bins};

    auto run_spec_of = [&](size_t i)
    {
        auto rule_entries = runs.rules.subspan(i * map_size, map_size);
        return ca::RunSpec{
            .rule = {
                .state_count = spec.state_count,
                .count_self = spec.count_self,
                .map9 = {rule_entries.begin(), rule_entries.end()}},
            .seed = runs.seeds[i],
            .size = spec.size,
            .steps = spec.steps,
            .topology = ca::Topology::Torus,
            .time_bins = spec.time_bins
        };
    };

    auto initial_of = [&](size_t i, unsigned worker)
    {
        auto& recipe = recipes[worker][runs.recipe_index[i]];
        if (!recipe)
            recipe.emplace(spec.recipes[runs.recipe_index[i]]);
        return recipe->initial_state(spec.size, runs.seeds[i], spec.state_count);
    };

    // Steps a run from `initial` with the metrics of `which` (indices into
    // spec.metrics) and returns them; `stop` may end the run early.
    auto measure = [&](const ca::RunSpec& run_spec, std::span<const ca::State> initial,
                       const std::vector<size_t>& which, ca::RunStop* stop = nullptr)
    {
        auto metrics = std::vector<ca::metrics::MetricPtr>{};
        for (auto m : which)
            metrics.push_back(ca::metrics::make_metric(spec.metrics[m]));
        ca::run(run_spec, initial, metrics, {}, stop);
        return metrics;
    };

    // The names of the metrics of the first pass, for the stops.
    auto judged_names = std::vector<std::string>{};
    for (auto m : judged)
        judged_names.push_back(spec.metrics[m]);
    auto stopping = !spec.dull_stops.empty();

    auto dull_test = [&](const ca::Record& record)
    {
        for (size_t k=0; k<spec.drop_tests.size(); ++k)
            if (ca::dull::is_dull(spec.drop_tests[k], record, info))
                return static_cast<int64_t>(k);
        return int64_t{-1};
    };

    auto run_one = [&](size_t i, unsigned worker)
    {
        auto initial = initial_of(i, worker);
        init_hashes[i] = ca::metrics::frame_hash(initial);
        auto run_spec = run_spec_of(i);
        auto& record = records[i];

        auto stopper = std::optional<ca::dull::Stopper>{};
        if (stopping)
            stopper.emplace(spec.dull_stops, spec.drop_tests, judged_names, info);
        auto first = measure(run_spec, initial, judged, stopper ? &*stopper : nullptr);
        if (stopper && stopper->stopped())
        {
            // Stopped: no metric values.
            record.set(DullTestColumn, static_cast<int64_t>(stopper->stopped()->drop));
            record.set(DullStepColumn, static_cast<int64_t>(stopper->stopped()->step));
            complete[i] = 0;
            return;
        }
        auto finish_tests = [&]
        {
            if (!spec.drop_tests.empty())
                record.set(DullTestColumn, dull_test(record));
            if (stopping)
                record.set(DullStepColumn, int64_t{-1});
        };
        if (!lookahead)
        {
            for (const auto& m : first)
                m->finish(record);
            finish_tests();
            return;
        }

        auto partial = ca::Record{};
        for (const auto& m : first)
            m->finish(partial);
        auto dull = dull_test(partial);
        if (dull >= 0)
        {
            record = std::move(partial);
            record.set(DullTestColumn, dull);
            if (stopping)
                record.set(DullStepColumn, int64_t{-1});
            complete[i] = 0;
            return;
        }

        // Not dull: the other metrics, then all columns in the order of
        // spec.metrics.
        auto second = measure(run_spec, initial, rest);
        auto by_index = std::vector<const ca::metrics::Metric*>(spec.metrics.size());
        for (size_t k=0; k<judged.size(); ++k)
            by_index[judged[k]] = first[k].get();
        for (size_t k=0; k<rest.size(); ++k)
            by_index[rest[k]] = second[k].get();
        for (const auto* m : by_index)
            m->finish(record);
        record.set(DullTestColumn, dull);
        if (stopping)
            record.set(DullStepColumn, int64_t{-1});
    };

    // Records wait here until a complete record gives the columns' shapes.
    auto pending = std::vector<size_t>{};
    auto flush = [&]
    {
        for (auto i : pending)
        {
            if (complete[i])
                columns.add(i, init_hashes[i], records[i]);
            else
                columns.add_partial(i, init_hashes[i], records[i]);
            records[i] = {};
        }
        pending.clear();
    };

    auto chunk_done = [&](size_t begin, size_t end)
    {
        for (auto i=begin; i<end; ++i)
        {
            pending.push_back(i);
            if (!columns.ready() && complete[i])
                columns.init(records[i]);
        }
        if (columns.ready())
            flush();
        if (options.progress)
            options.progress({.done = end, .total = count});
    };

    if (!process_in_chunks(count, workers, run_one, chunk_done, options.stop))
        throw BatchCancelled{};

    if (count == 0)
        return {};
    if (!columns.ready())
    {
        // Every run was dull: run 0 measured fully, only for the shapes.
        auto initial = initial_of(0, 0);
        auto all = judged;
        all.insert(all.end(), rest.begin(), rest.end());
        std::ranges::sort(all);
        auto shape = ca::Record{};
        for (const auto& m : measure(run_spec_of(0), initial, all))
            m->finish(shape);
        shape.set(DullTestColumn, int64_t{-1});
        if (stopping)
            shape.set(DullStepColumn, int64_t{-1});
        columns.init(shape);
        flush();
    }
    return columns.take();
}

} // namespace ca_gold_pan
