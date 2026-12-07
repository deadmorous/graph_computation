/** @file
 * @brief Metric registry.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/metrics/metric.hpp"

#include "ca/metrics/basic.hpp"
#include "ca/metrics/context_entropy.hpp"
#include "ca/metrics/damage.hpp"
#include "ca/metrics/growth.hpp"
#include "ca/metrics/periods.hpp"
#include "ca/metrics/spatial.hpp"
#include "ca/metrics/temporal.hpp"

#include <format>
#include <stdexcept>


namespace ca::metrics {

namespace {

struct Entry final
{
    std::string_view name;
    MetricPtr (*make)();
};

template <typename T>
auto make() -> MetricPtr
{ return std::make_unique<T>(); }

constexpr Entry registry[] = {
    { "activity", make<Activity> },
    { "state_entropy", make<StateEntropy> },
    { "global_cycle", make<GlobalCycle> },
    { "periods", make<Periods> },
    { "context_entropy", make<ContextEntropy> },
    { "spatial_corr", make<SpatialCorrelation> },
    { "euler", make<Euler> },
    { "temporal_mi", make<TemporalMutualInformation> },
    { "shift_matching", make<ShiftMatching> },
    { "damage", make<DamageSpreading> },
    { "growth", make<Growth> }
};

} // anonymous namespace


auto metric_names() -> std::vector<std::string_view>
{
    auto result = std::vector<std::string_view>{};
    for (const auto& e : registry)
        result.push_back(e.name);
    return result;
}

auto make_metric(std::string_view name) -> MetricPtr
{
    for (const auto& e : registry)
        if (e.name == name)
            return e.make();
    throw std::invalid_argument(std::format("Unknown metric '{}'", name));
}

} // namespace ca::metrics
