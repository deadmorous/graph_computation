/** @file
 * @brief Python bindings of ca_gold_pan: the extension module `_ca_gold_pan`.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca_gold_pan/batch.hpp"
#include "ca_gold_pan/recipe.hpp"
#include "ca_gold_pan/version.hpp"

#include "gc_app/nodes/cell_aut/rule_reader.hpp"
#include "gc_app/types/cell2d_rules.hpp"

#include "ca/metrics/basic.hpp"
#include "ca/metrics/metric.hpp"
#include "ca/rule_code.hpp"
#include "ca/sum_rule.hpp"

#include <nanobind/nanobind.h>
#include <nanobind/ndarray.h>
#include <nanobind/stl/function.h>
#include <nanobind/stl/string.h>
#include <nanobind/stl/string_view.h>
#include <nanobind/stl/tuple.h>
#include <nanobind/stl/vector.h>

#include <Python.h>

#include <format>
#include <string>
#include <tuple>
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
    nb::object progress) -> nb::dict
{
    auto spec = ca_gold_pan::BatchSpec{
        .state_count = state_count,
        .count_self = count_self,
        .size = {width, height},
        .steps = steps,
        .time_bins = time_bins,
        .metrics = std::move(metrics),
        .recipes = std::move(recipes)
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

auto parse_rule_code(std::string_view code)
    -> std::tuple<uint8_t, bool, nb::object>
{
    auto rule = ca::parse_rule_code(code);
    return {rule.state_count, rule.count_self,
            to_numpy(std::move(rule.map9), {rule.map9.size()})};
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

} // anonymous namespace


NB_MODULE(_ca_gold_pan, m)
{
    m.doc() = "C++ core of ca_gold_pan: batch runs of cellular automata.";

    m.def("code_version",
          [] { return std::string{ca_gold_pan::code_version()}; },
          "`git describe --always --dirty` of the repository at build time.");

    m.def("metric_names", &metric_names,
          "Names of all metrics the batch runner knows.");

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
R"(Runs a batch of B runs sharing state count, count_self, size and protocol.

rules: uint8 array (B, M), M = required_map_size(state_count, count_self);
    entries are states or 255 (no change).
recipe_index: uint32 array (B,), indices into `recipes` (recipe texts).
seeds: uint64 array (B,).
progress: called as progress(done, total) between chunks of runs.

Returns a dict of numpy arrays, column name -> (B,) or (B, length): first
init_hash (uint64), then the metric columns. The GIL is released while
running; Ctrl+C stops the batch.)");

    m.def("check_recipe",
          [](std::string_view recipe) { ca_gold_pan::Recipe{recipe}; },
          "recipe"_a,
          "Parses and compiles a recipe; raises ValueError if it breaks the contract.");

    m.def("initial_state", &initial_state,
          "recipe"_a, "width"_a, "height"_a, "seed"_a, "state_count"_a,
          "The initial field (height, width) of uint8 a recipe makes.");

    m.def("frame_hash", &frame_hash, "field"_a,
          "The frame hash of a field (as init_hash in batch results).");

    m.def("parse_rule_code", &parse_rule_code, "code"_a,
          "(state_count, count_self, table) of a rule code such as '2n:00-100000'.");

    m.def("rule_code", &rule_code, "state_count"_a, "count_self"_a, "table"_a,
          "The rule code of a rule table.");

    m.def("read_rule_file", &read_rule_file, "path"_a,
          "The rule code of a .rul file (count_self is not stored there: false).");
}
