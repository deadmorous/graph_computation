/** @file
 * @brief Python bindings of ca_gold_pan: the extension module `_ca_gold_pan`.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca_gold_pan/batch.hpp"
#include "ca_gold_pan/parallel.hpp"
#include "ca_gold_pan/recipe.hpp"
#include "ca_gold_pan/rule_family.hpp"
#include "ca_gold_pan/version.hpp"

#include "gc_app/nodes/cell_aut/rule_reader.hpp"
#include "gc_app/types/cell2d_rules.hpp"

#include "ca/dull.hpp"
#include "ca/init_islands.hpp"
#include "ca/metrics/basic.hpp"
#include "ca/metrics/metric.hpp"
#include "ca/rule_analysis.hpp"
#include "ca/rule_code.hpp"
#include "ca/step.hpp"
#include "ca/sum_rule.hpp"

#include <nanobind/nanobind.h>
#include <nanobind/ndarray.h>
#include <nanobind/stl/function.h>
#include <nanobind/stl/optional.h>
#include <nanobind/stl/string.h>
#include <nanobind/stl/string_view.h>
#include <nanobind/stl/tuple.h>
#include <nanobind/stl/vector.h>

#include <Python.h>

#include <algorithm>
#include <format>
#include <limits>
#include <string>
#include <tuple>
#include <variant>
#include <vector>


namespace nb = nanobind;
using namespace nb::literals;

namespace {

template <typename T, size_t Dims>
using InArray = nb::ndarray<const T, nb::numpy, nb::ndim<Dims>, nb::c_contig, nb::device::cpu>;


// A numpy array owning `values`, with the given shape.
template <typename T>
auto to_numpy(std::vector<T> values, std::vector<size_t> shape) -> nb::object
{
    auto* owned = new std::vector<T>(std::move(values));
    auto owner = nb::capsule(
        owned, [](void* p) noexcept { delete static_cast<std::vector<T>*>(p); });
    return nb::cast(nb::ndarray<nb::numpy, T>(
        owned->data(), shape.size(), shape.data(), owner));
}

// Tests or stops of ca::dull from Python: each item a name, or a pair (name,
// {parameter: value}).
auto tests_from(const nb::handle& items, std::string_view what) -> std::vector<ca::dull::Test>
{
    auto result = std::vector<ca::dull::Test>{};
    for (auto item : items)
    {
        if (nb::isinstance<nb::str>(item))
        {
            result.emplace_back(nb::cast<std::string>(item));
            continue;
        }
        auto pair = nb::cast<nb::sequence>(item);
        if (nb::len(pair) != 2 || !nb::isinstance<nb::str>(pair[0])
            || !nb::isinstance<nb::dict>(pair[1]))
            throw std::invalid_argument(std::format(
                "{}: each item is a name or a pair (name, {{parameter: value}})", what));
        auto params = ca::dull::Params{};
        for (auto [key, value] : nb::cast<nb::dict>(pair[1]))
        {
            if (!nb::isinstance<nb::str>(key)
                || !(nb::isinstance<nb::float_>(value) || nb::isinstance<nb::int_>(value))
                || nb::isinstance<nb::bool_>(value))
                throw std::invalid_argument(std::format(
                    "{}: parameters are names with numbers", what));
            params.emplace_back(nb::cast<std::string>(key), nb::cast<double>(value));
        }
        result.emplace_back(nb::cast<std::string>(pair[0]), std::move(params));
    }
    return result;
}

auto defaults_dict(const std::vector<std::pair<std::string_view, double>>& params) -> nb::dict
{
    auto result = nb::dict{};
    for (const auto& [name, value] : params)
        result[nb::str(name.data(), name.size())] = value;
    return result;
}

auto metric_names() -> std::vector<std::string>
{
    auto names = ca::metrics::metric_names();
    return {names.begin(), names.end()};
}

auto run_batch(
    uint8_t state_count,
    bool count_self,
    uint32_t width,
    uint32_t height,
    uint32_t steps,
    uint32_t time_bins,
    std::vector<std::string> metrics,
    std::vector<std::string> recipes,
    InArray<uint8_t, 2> rules,
    InArray<uint32_t, 1> recipe_index,
    InArray<uint64_t, 1> seeds,
    unsigned threads,
    nb::object progress,
    const nb::list& drop_tests,
    bool lookahead,
    const nb::list& dull_stops) -> nb::dict
{
    auto spec = ca_gold_pan::BatchSpec{
        .state_count = state_count,
        .count_self = count_self,
        .size = {width, height},
        .steps = steps,
        .time_bins = time_bins,
        .metrics = std::move(metrics),
        .recipes = std::move(recipes),
        .drop_tests = tests_from(drop_tests, "drop_tests"),
        .dull_stops = tests_from(dull_stops, "dull_stops"),
        .lookahead = lookahead
    };
    auto map_size = ca::required_map_size(state_count, count_self, 9);
    if (rules.shape(1) != map_size)
        throw std::invalid_argument(std::format(
            "run_batch: rules must have {} columns for {} states "
            "(count_self={}), got {}",
            map_size, state_count, count_self, rules.shape(1)));
    if (rules.shape(0) != seeds.shape(0))
        throw std::invalid_argument(std::format(
            "run_batch: {} rules but {} seeds", rules.shape(0), seeds.shape(0)));

    auto runs = ca_gold_pan::BatchRuns{
        .rules = {rules.data(), rules.size()},
        .recipe_index = {recipe_index.data(), recipe_index.size()},
        .seeds = {seeds.data(), seeds.size()}
    };

    // Between chunks: report progress and let Ctrl+C stop the batch.
    auto on_progress = [&](const ca_gold_pan::BatchProgress& p)
    {
        auto gil = nb::gil_scoped_acquire{};
        if (!progress.is_none())
            progress(p.done, p.total);
        if (PyErr_CheckSignals() != 0)
            throw nb::python_error();
    };

    auto columns = std::vector<ca_gold_pan::Column>{};
    {
        auto no_gil = nb::gil_scoped_release{};
        columns = ca_gold_pan::run_batch(
            spec, runs, {.thread_count = threads, .progress = on_progress});
    }

    auto count = seeds.shape(0);
    auto result = nb::dict{};
    for (auto& column : columns)
    {
        auto shape = column.length == 0
            ? std::vector<size_t>{count}
            : std::vector<size_t>{count, column.length};
        result[column.name.c_str()] = std::visit(
            [&](auto& data) { return to_numpy(std::move(data), shape); },
            column.data);
    }
    return result;
}

// A record from a dict of column values: int, float, None (a null number) and lists of
// float or None; other values (strings, booleans, integers beyond int64) are left out.
auto record_from(const nb::dict& values) -> ca::Record
{
    constexpr auto NaN = std::numeric_limits<double>::quiet_NaN();
    auto record = ca::Record{};
    for (auto [key, value] : values)
    {
        auto name = nb::cast<std::string>(key);
        if (value.is_none())
            record.set(name, NaN);
        else if (nb::isinstance<nb::bool_>(value) || nb::isinstance<nb::str>(value))
            continue;
        else if (nb::isinstance<nb::int_>(value))
        {
            auto i = int64_t{};
            if (nb::try_cast(value, i))     // not for uint64 above int64 (init_hash)
                record.set(name, i);
        }
        else if (nb::isinstance<nb::float_>(value))
            record.set(name, nb::cast<double>(value));
        else if (nb::isinstance<nb::list>(value))
        {
            auto series = std::vector<double>{};
            for (auto v : nb::cast<nb::list>(value))
                series.push_back(v.is_none() ? NaN : nb::cast<double>(v));
            record.set(name, std::move(series));
        }
    }
    return record;
}

auto initial_state(
    std::string_view recipe,
    uint32_t width,
    uint32_t height,
    uint64_t seed,
    uint8_t state_count) -> nb::object
{
    auto field = ca_gold_pan::Recipe{recipe}.initial_state(
        {width, height}, seed, state_count);
    return to_numpy(std::move(field), {height, width});
}

auto frame_hash(InArray<uint8_t, 2> field) -> uint64_t
{ return ca::metrics::frame_hash({field.data(), field.size()}); }

auto step_field(std::string_view code, InArray<uint8_t, 2> field, uint32_t steps)
    -> nb::object
{
    auto rule = ca::parse_rule_code(code);
    auto height = field.shape(0);
    auto width = field.shape(1);
    auto size = ca::Size{static_cast<uint32_t>(width), static_cast<uint32_t>(height)};
    auto a = std::vector<ca::State>(field.data(), field.data() + field.size());
    auto b = std::vector<ca::State>(a.size());
    {
        auto no_gil = nb::gil_scoped_release{};
        for (auto t = uint32_t{0}; t < steps; ++t)
        {
            ca::step(b, a, size, rule, ca::Topology::Torus);
            std::swap(a, b);
        }
    }
    return to_numpy(std::move(a), {height, width});
}

auto parse_rule_code(std::string_view code)
    -> std::tuple<uint8_t, bool, nb::object>
{
    auto rule = ca::parse_rule_code(code);
    auto size = rule.map9.size();
    return {rule.state_count, rule.count_self, to_numpy(std::move(rule.map9), {size})};
}

// Rule features (ca::analysis::rule_features) of many rules, on threads: a dict of
// columns, each a list with one value per rule (float, int, or a list of floats).
auto rule_features(const std::vector<std::string>& codes, uint32_t steps, unsigned threads,
                   uint32_t tile_budget, bool stability) -> nb::dict
{
    auto rules = std::vector<ca::SumRule>{};
    rules.reserve(codes.size());
    for (const auto& code : codes)
        rules.push_back(ca::parse_rule_code(code));
    auto options = ca::analysis::FeatureOptions{.steps = steps};
    options.tile_budget = tile_budget;
    options.stability = stability;
    auto records = std::vector<ca::Record>(rules.size());
    {
        auto no_gil = nb::gil_scoped_release{};
        ca_gold_pan::process_in_chunks(
            rules.size(), threads,
            [&](size_t i, unsigned) { records[i] = ca::analysis::rule_features(rules[i], options); },
            [](size_t, size_t) {});
    }
    auto result = nb::dict{};
    if (records.empty())
        return result;
    for (size_t c=0; c<records[0].columns().size(); ++c)
    {
        auto column = nb::list{};
        for (const auto& record : records)
            std::visit([&](const auto& value) { column.append(nb::cast(value)); },
                       record.columns()[c].second);
        result[records[0].columns()[c].first.c_str()] = column;
    }
    return result;
}

auto mean_field_series(std::string_view code, const std::vector<double>& p0, uint32_t steps)
    -> nb::dict
{
    auto s = ca::analysis::mean_field_series(ca::parse_rule_code(code), p0, steps);
    auto n = p0.size();
    auto shares = std::vector<double>{};
    for (const auto& p : s.shares)
        shares.insert(shares.end(), p.begin(), p.end());
    auto result = nb::dict{};
    result["shares"] = to_numpy(std::move(shares), {s.shares.size(), n});
    result["activity"] = to_numpy(std::move(s.activity), {steps});
    result["memory"] = to_numpy(std::move(s.memory), {steps});
    return result;
}

auto rule_code(uint8_t state_count, bool count_self, InArray<uint8_t, 1> table)
    -> std::string
{
    return ca::rule_code({
        .state_count = state_count,
        .count_self = count_self,
        .map9 = {table.data(), table.data() + table.size()}});
}

auto read_rule_file(const std::string& path) -> std::string
{
    return ca::rule_code(
        gc_app::to_ca_rule(gc_app::cell_aut::read_rules(path)));
}

auto canonical_rule(std::string_view code) -> std::tuple<std::string, bool>
{
    auto c = ca::canonical(ca::parse_rule_code(code));
    return {ca::rule_code(c.rule), c.flipped};
}

auto flip_rule(std::string_view code) -> std::string
{ return ca::rule_code(ca::flip(ca::parse_rule_code(code))); }

auto family_rules(
        std::string_view family, uint8_t state_count, bool count_self,
        uint64_t first, uint64_t last, bool canonical)
    -> nb::dict
{
    auto rules = ca_gold_pan::family_rules(
        ca_gold_pan::parse_family(family), state_count, count_self, first, last, canonical);
    auto index = std::vector<uint64_t>{};
    auto flipped = std::vector<uint8_t>{};
    auto codes = nb::list{};
    index.reserve(rules.size());
    flipped.reserve(rules.size());
    for (const auto& r : rules)
    {
        index.push_back(r.index);
        flipped.push_back(r.flipped ? 1 : 0);
        codes.append(ca::rule_code(r.rule));
    }
    auto count = rules.size();
    auto result = nb::dict{};
    result["index"] = to_numpy(std::move(index), {count});
    result["flipped"] = to_numpy(std::move(flipped), {count});
    result["code"] = codes;
    return result;
}

auto enum_index(std::string_view code) -> uint64_t
{ return ca_gold_pan::enum_index(ca::parse_rule_code(code)); }

// The first islands of N states (ca::init_islands::enumerate): their codes, in
// ordinal order, and the last complete box.
auto enumerate_islands(uint8_t state_count, uint64_t budget,
                       std::optional<std::tuple<uint32_t, uint32_t>> last_box)
    -> std::tuple<std::vector<std::string>, std::tuple<uint32_t, uint32_t>>
{
    namespace ii = ca::init_islands;
    auto box = std::optional<ii::Box>{};
    if (last_box)
        box = ii::Box{std::get<0>(*last_box), std::get<1>(*last_box)};
    auto e = ii::enumerate(state_count, budget, box);
    auto codes = std::vector<std::string>{};
    codes.reserve(e.islands.size());
    for (const auto& island : e.islands)
        codes.push_back(ii::island_code(island, state_count));
    return {std::move(codes), {e.last_complete_box.width, e.last_complete_box.height}};
}

// Pre-runs of islands given by their codes (ca::init_islands::pre_run) and whether
// any of the profiles keeps each: a dict of columns, one entry per island.
auto pre_run_islands(std::string_view code, const std::vector<std::string>& islands,
                     uint32_t steps, uint32_t transient, uint32_t growth,
                     uint32_t interior_depth, double still_share, uint32_t merge_cells,
                     const std::vector<std::string>& profiles, double max_speed,
                     bool keep_spaceships, uint32_t early_step,
                     std::optional<double> early_speed, double early_share,
                     uint32_t debris_steps, uint32_t part_steps) -> nb::dict
{
    namespace ii = ca::init_islands;
    auto rule = ca::parse_rule_code(code);
    auto parsed = std::vector<ii::Island>{};
    parsed.reserve(islands.size());
    for (const auto& c : islands)
        parsed.push_back(ii::parse_island_code(c, rule.state_count));
    if (profiles.empty())
        throw std::invalid_argument("no island profile given (movers, fillers)");
    auto ps = std::vector<ii::Profile>{};
    for (const auto& profile : profiles)
    {
        auto p = ii::Profile{.max_speed = max_speed, .keep_spaceships = keep_spaceships};
        if (profile == "movers")
            p.kind = ii::Profile::Kind::Movers;
        else if (profile == "fillers")
            p.kind = ii::Profile::Kind::Fillers;
        else
            throw std::invalid_argument(std::format(
                "unknown island profile '{}' (movers, fillers)", profile));
        ps.push_back(p);
    }
    auto options = ii::PreRunOptions{.steps = steps, .transient = transient,
                                     .growth = growth, .interior_depth = interior_depth,
                                     .still_share = still_share, .merge_cells = merge_cells,
                                     .early_step = early_step,
                                     .early_speed = early_speed.value_or(max_speed),
                                     .early_share = early_share,
                                     .debris_steps = debris_steps, .part_steps = part_steps};
    auto results = std::vector<ii::PreRunResult>{};
    {
        auto no_gil = nb::gil_scoped_release{};
        results = ii::pre_run(rule, parsed, options);
    }
    auto outcome = nb::list{};
    auto kept = nb::list{};
    auto period = nb::list{}, dx = nb::list{}, dy = nb::list{}, found = nb::list{};
    auto into = nb::list{}, root = nb::list{}, width = nb::list{}, height = nb::list{};
    auto cells = nb::list{}, speed = nb::list{}, interior = nb::list{};
    auto steps_run = nb::list{};
    auto ships = nb::list{}, debris = nb::list{}, ship_codes = nb::list{};
    for (const auto& r : results)
    {
        ships.append(r.ships);
        debris.append(r.debris_cells);
        auto codes = nb::list{};
        for (const auto& ship : r.ship_islands)
            codes.append(ii::island_code(ship, rule.state_count));
        ship_codes.append(codes);
        outcome.append(std::string{ii::outcome_name(r.outcome)});
        kept.append(std::ranges::any_of(ps, [&](const auto& p) { return ii::kept(p, r); }));
        period.append(r.period);
        dx.append(r.dx);
        dy.append(r.dy);
        found.append(r.found_step);
        into.append(r.merged_into);
        root.append(r.merged_root);
        width.append(r.width);
        height.append(r.height);
        cells.append(r.cells);
        speed.append(r.growth_speed);
        interior.append(r.interior_change);
        steps_run.append(r.steps_run);
    }
    auto result = nb::dict{};
    result["outcome"] = outcome;
    result["kept"] = kept;
    result["period"] = period;
    result["dx"] = dx;
    result["dy"] = dy;
    result["found_step"] = found;
    result["merged_into"] = into;
    result["merged_root"] = root;
    result["width"] = width;
    result["height"] = height;
    result["cells"] = cells;
    result["growth_speed"] = speed;
    result["interior_change"] = interior;
    result["steps_run"] = steps_run;
    result["ships"] = ships;
    result["debris_cells"] = debris;
    result["ship_codes"] = ship_codes;
    return result;
}

} // anonymous namespace


NB_MODULE(_ca_gold_pan, m)
{
    m.doc() = "C++ core of ca_gold_pan: batch runs of cellular automata.";

    m.def("code_version",
          [] { return std::string{ca_gold_pan::code_version()}; },
          "`git describe --always --dirty` of the repository at build time.");

    m.def("metric_names", &metric_names,
          "Names of all metrics the batch runner knows.");

    m.def("dull_test_names",
          [] {
              auto names = ca::dull::test_names();
              return std::vector<std::string>{names.begin(), names.end()};
          },
          "Names of the dull tests (ca::dull), usable as drop tests.");

    m.def("dull_test_metrics",
          [](std::string_view name) {
              auto names = ca::dull::required_metrics(name);
              return std::vector<std::string>{names.begin(), names.end()};
          },
          "name"_a, "The metrics whose columns a dull test reads.");

    m.def("dull_test_params",
          [](std::string_view name) { return defaults_dict(ca::dull::parameters(name)); },
          "name"_a, "The parameters of a dull test with their defaults.");

    m.def("check_dull_test",
          [](std::string_view name, const nb::dict& params)
          {
              auto list = nb::list{};
              list.append(nb::make_tuple(nb::str(name.data(), name.size()), params));
              ca::dull::validate(tests_from(list, "test").front());
          },
          "name"_a, "params"_a,
          "Raises ValueError unless the test is known and the parameters are valid.");

    m.def("dull_test",
          [](std::string_view name, const nb::dict& record, uint32_t width, uint32_t height,
             const nb::dict& params)
          {
              auto info = ca::metrics::RunInfo{.size = {width, height}};
              auto list = nb::list{};
              list.append(nb::make_tuple(nb::str(name.data(), name.size()), params));
              return ca::dull::is_dull(tests_from(list, "test").front(), record_from(record),
                                       info);
          },
          "name"_a, "record"_a, "width"_a, "height"_a, "params"_a = nb::dict{},
          "Whether dull test `name` (with `params`) calls the run of `record` (a dict of "
          "column values, as in a scan row; null numbers as None) on a width x height "
          "field dull.");

    m.def("dull_stop_names",
          [] {
              auto names = ca::dull::stop_names();
              return std::vector<std::string>{names.begin(), names.end()};
          },
          "Names of the dull stops (ca::dull).");

    m.def("dull_stop_params",
          [](std::string_view name) { return defaults_dict(ca::dull::stop_parameters(name)); },
          "name"_a, "The parameters of a dull stop with their defaults.");

    m.def("check_dull_stops",
          [](const nb::list& stops, const nb::list& drop_tests,
             std::vector<std::string> metrics, uint32_t steps, uint32_t time_bins)
          {
              ca::dull::validate_stops(
                  tests_from(stops, "dull_stops"), tests_from(drop_tests, "drop_tests"),
                  metrics, {.step_count = steps, .time_bins = time_bins});
          },
          "stops"_a, "drop_tests"_a, "metrics"_a, "steps"_a, "time_bins"_a,
          "Raises ValueError unless the stops (as in run_batch) are valid with the drop "
          "tests, metrics and time bins.");

    m.def("required_map_size",
          [](uint8_t state_count, bool count_self)
          { return ca::required_map_size(state_count, count_self, 9); },
          "state_count"_a, "count_self"_a,
          "Number of rule table entries: the maximum neighborhood sum plus one.");

    m.def("run_batch", &run_batch,
          nb::kw_only(),
          "state_count"_a, "count_self"_a, "width"_a, "height"_a,
          "steps"_a, "time_bins"_a, "metrics"_a, "recipes"_a,
          "rules"_a, "recipe_index"_a, "seeds"_a,
          "threads"_a = 0, "progress"_a = nb::none(),
          "drop_tests"_a = nb::list{}, "lookahead"_a = false, "dull_stops"_a = nb::list{},
R"(Runs a batch of B runs sharing state count, count_self, size and protocol.

rules: uint8 array (B, M), M = required_map_size(state_count, count_self);
    entries are states or 255 (no change).
recipe_index: uint32 array (B,), indices into `recipes` (recipe texts).
seeds: uint64 array (B,).
progress: called as progress(done, total) between chunks of runs.
drop_tests: dull tests (dull_test_names()), evaluated in order on each finished
    run: names, or pairs (name, {parameter: value}).
lookahead: judge first: step each run with the metrics the drop tests read; step
    the runs that aren't dull again with the other metrics. In a dull run's row,
    the columns of metrics no drop test reads are then unspecified (NaN or 0).
dull_stops: dull stops (dull_stop_names()), as drop_tests; each ends a run early
    as dull by the drop test of its name.

Returns a dict of numpy arrays, column name -> (B,) or (B, length): first
init_hash (uint64), then the metric columns, then, if there are drop tests,
dull_test (int64): the index into drop_tests of the first test that called the
run dull, or -1; then, if there are stops, dull_step (int64): the last step of a
run a stop ended, or -1 (its metric columns are then unspecified). The GIL is
released while running; Ctrl+C stops the batch.)");

    m.def("check_recipe",
          [](std::string_view recipe) { ca_gold_pan::Recipe{recipe}; },
          "recipe"_a,
          "Parses and compiles a recipe; raises ValueError if it breaks the contract.");

    m.def("initial_state", &initial_state,
          "recipe"_a, "width"_a, "height"_a, "seed"_a, "state_count"_a,
          "The initial field (height, width) of uint8 a recipe makes.");

    m.def("frame_hash", &frame_hash, "field"_a,
          "The frame hash of a field (as init_hash in batch results).");

    m.def("step_field", &step_field, "code"_a, "field"_a, "steps"_a,
          "The field (height, width) of uint8 after `steps` steps of a rule on a torus.");

    m.def("parse_rule_code", &parse_rule_code, "code"_a,
          "(state_count, count_self, table) of a rule code such as '2n:00-100000'.");

    m.def("rule_features", &rule_features, "codes"_a, "steps"_a = 100, "threads"_a = 0,
          "tile_budget"_a = ca::analysis::FeatureOptions{}.tile_budget,
          "stability"_a = true,
          "Features of rules from their tables alone (vibe 000013; "
          "ca_gold_pan/doc/rule-features.md): a dict of columns, each a list with one value "
          "per rule (a number, or a list per state or per mean-field start). tile_budget 0 "
          "skips the tilings, stability false the stability of fixed ends (most of the "
          "cost). The GIL is released while computing.");
    m.def("mean_field_series", &mean_field_series, "code"_a, "p0"_a, "steps"_a,
          "The mean-field series of a rule from state shares p0: a dict with 'shares' "
          "(steps + 1, N), 'activity' and 'memory' (steps; of the step from each shares row).");

    m.def("rule_code", &rule_code, "state_count"_a, "count_self"_a, "table"_a,
          "The rule code of a rule table.");

    m.def("canonical_rule", &canonical_rule, "code"_a,
          "(canonical code, flipped): the canonical one of a rule and its flipped twin, and "
          "whether it is the twin.");
    m.def("flip_rule", &flip_rule, "code"_a,
          "The flipped twin of a rule: states v -> N-1-v, sums s -> S-s.");
    m.def("family_rules", &family_rules, "family"_a, "state_count"_a, "count_self"_a,
          "first"_a, "last"_a, "canonical"_a,
          "Rules of a family (sum9-enum/v1, sum9-uniform/v1) for indices first..last: a dict "
          "with 'index' (uint64), 'flipped' (uint8) and 'code' (list of rule codes). With "
          "canonical, sum9-enum skips non-canonical tables and sum9-uniform gives canonical "
          "forms.");
    m.def("enum_space_size", &ca_gold_pan::enum_space_size, "state_count"_a, "count_self"_a,
          "Number of sum9-enum/v1 rules, or None if not below 2^64.");
    m.def("enum_index", &enum_index, "code"_a, "The sum9-enum/v1 index of a rule.");
    m.def("enumerate_islands", &enumerate_islands, "state_count"_a, "budget"_a,
          "last_box"_a = nb::none(),
          "Codes of the first islands of N states in ordinal order (at most budget, none "
          "past box last_box (width, height)), and the last complete box.");
    m.def("pre_run_islands", &pre_run_islands, "code"_a, "islands"_a, "steps"_a = 64,
          "transient"_a = 10, "growth"_a = 8, "interior_depth"_a = 4,
          "still_share"_a = 0.05, "merge_cells"_a = 1024,
          "profiles"_a = std::vector<std::string>{"movers"}, "max_speed"_a = 0.75,
          "keep_spaceships"_a = false, "early_step"_a = 24, "early_speed"_a = nb::none(),
          "early_share"_a = 0.25, "debris_steps"_a = 256, "part_steps"_a = 256,
          "Exact pre-runs of islands (codes) under a rule, with merging, the early "
          "stop (early_speed defaults to max_speed) and spaceships with debris "
          "(debris_steps 0: off): a dict of columns (outcome, kept: by any of the "
          "profiles, period, dx, dy, found_step, merged_into, merged_root, width, height, "
          "cells, growth_speed, interior_change, steps_run, ships, debris_cells, "
          "ship_codes: a list of island codes per island).");
    m.def("read_rule_file", &read_rule_file, "path"_a,
          "The rule code of a .rul file (count_self is not stored there: false).");
}
