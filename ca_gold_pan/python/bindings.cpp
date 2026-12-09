/** @file
 * @brief Python bindings of ca_gold_pan: the extension module `_ca_gold_pan`.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca_gold_pan/version.hpp"

#include "ca/metrics/metric.hpp"

#include <nanobind/nanobind.h>
#include <nanobind/stl/string.h>
#include <nanobind/stl/string_view.h>
#include <nanobind/stl/vector.h>

#include <string>
#include <vector>


namespace nb = nanobind;

namespace {

auto metric_names() -> std::vector<std::string>
{
    auto names = ca::metrics::metric_names();
    return {names.begin(), names.end()};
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
}
