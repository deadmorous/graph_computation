/** @file
 * @brief Rule pre-analysis (vibe 000013).
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/rule_analysis.hpp"

#include "ca/rng.hpp"

#include <algorithm>
#include <cmath>
#include <limits>
#include <numeric>
#include <stdexcept>


namespace ca::analysis {

namespace {

constexpr auto NaN = std::numeric_limits<double>::quiet_NaN();

// The rule as a table of next states by own state and neighbor sum (8 neighbors).
class Table final
{
public:
    explicit Table(const SumRule& rule) :
        n_{rule.state_count},
        max_sum_{8 * (static_cast<int>(rule.state_count) - 1)}
    {
        validate(rule, Topology::Torus);
        next_.resize(static_cast<size_t>(n_) * (max_sum_ + 1));
        for (int v=0; v<n_; ++v)
            for (int s=0; s<=max_sum_; ++s)
                next_[v * (max_sum_ + 1) + s] = next_state(
                    rule.map9.data(), static_cast<State>(v), s + (rule.count_self ? v : 0));
    }

    auto states() const noexcept -> int { return n_; }
    auto max_sum() const noexcept -> int { return max_sum_; }

    // The next state of a cell in state v whose 8 neighbors sum to s.
    auto next(int v, int s) const noexcept -> int
    { return next_[v * (max_sum_ + 1) + s]; }

private:
    int n_;
    int max_sum_;
    std::vector<State> next_;
};

auto convolve(std::span<const double> a, std::span<const double> b) -> std::vector<double>
{
    auto result = std::vector<double>(a.size() + b.size() - 1, 0.);
    for (size_t i=0; i<a.size(); ++i)
        if (a[i] != 0)
            for (size_t j=0; j<b.size(); ++j)
                result[i + j] += a[i] * b[j];
    return result;
}

auto entropy(std::span<const double> p) -> double
{
    if (p.size() < 2)
        return 0;
    auto h = 0.;
    for (auto x : p)
        if (x > 0)
            h -= x * std::log2(x);
    return std::max(0., h / std::log2(static_cast<double>(p.size())));
}

auto step(const Table& table, std::span<const double> p) -> MeanFieldStep
{
    auto n = table.states();
    auto sums = neighbor_sum_distribution(p);
    auto joint = std::vector<double>(size_t(n) * n, 0.);   // [own][next]
    for (int v=0; v<n; ++v)
        if (p[v] > 0)
            for (int s=0; s<=table.max_sum(); ++s)
                joint[v * n + table.next(v, s)] += p[v] * sums[s];

    // Normalized: the total is (sum of p)^9, and a rounding error in the sum of the
    // shares would grow about eightfold per step of a series.
    auto total = std::accumulate(joint.begin(), joint.end(), 0.);
    for (auto& j : joint)
        j /= total;

    auto result = MeanFieldStep{.shares = std::vector<double>(n, 0.)};
    auto own = std::vector<double>(n, 0.);
    for (int v=0; v<n; ++v)
        for (int w=0; w<n; ++w)
        {
            own[v] += joint[v * n + w];
            result.shares[w] += joint[v * n + w];
            if (v != w)
                result.activity += joint[v * n + w];
        }
    auto mi = 0.;
    for (int v=0; v<n; ++v)
        for (int w=0; w<n; ++w)
            if (auto j = joint[v * n + w]; j > 0)
                mi += j * std::log2(j / (own[v] * result.shares[w]));
    auto h = entropy(p);
    mi = n < 2 ? 0. : std::max(0., mi / std::log2(static_cast<double>(n)));
    result.memory = h > 0 ? mi / h : 1.;
    return result;
}

auto series(const Table& table, std::span<const double> p0, uint32_t steps) -> MeanFieldSeries
{
    auto result = MeanFieldSeries{};
    result.shares.reserve(steps + 1);
    result.shares.emplace_back(p0.begin(), p0.end());
    for (uint32_t t=0; t<steps; ++t)
    {
        auto next = step(table, result.shares.back());
        result.activity.push_back(next.activity);
        result.memory.push_back(next.memory);
        result.shares.push_back(std::move(next.shares));
    }
    return result;
}

auto distance(std::span<const double> a, std::span<const double> b) -> double
{
    auto d = 0.;
    for (size_t i=0; i<a.size(); ++i)
        d = std::max(d, std::abs(a[i] - b[i]));
    return d;
}

struct SeriesEnd final
{
    SeriesKind kind{};
    int64_t period{};
    double entropy{};
    double activity{};
    double memory{};
};

auto classify(const MeanFieldSeries& s, const FeatureOptions& options) -> SeriesEnd
{
    auto last = s.shares.size() - 1;
    auto result = SeriesEnd{.kind = SeriesKind::Irregular};
    auto window = size_t{16};
    if (last >= 1 && distance(s.shares[last], s.shares[last - 1]) < options.tolerance)
        result = {.kind = SeriesKind::Fixed, .period = 1}, window = 1;
    else
        for (size_t q=2; q<=options.max_period && q<=last; ++q)
            if (distance(s.shares[last], s.shares[last - q]) < options.tolerance)
            {
                result = {.kind = SeriesKind::Cycle, .period = static_cast<int64_t>(q)};
                window = q;
                break;
            }
    window = std::min(window, last);
    if (window == 0)
    {
        result.entropy = entropy(s.shares[0]);
        return result;
    }
    for (size_t t=last - window; t<last; ++t)
    {
        result.entropy += entropy(s.shares[t + 1]);
        result.activity += s.activity[t];
        result.memory += s.memory[t];
    }
    result.entropy /= window;
    result.activity /= window;
    result.memory /= window;
    return result;
}

auto as_doubles(const auto& values) -> std::vector<double>
{ return {values.begin(), values.end()}; }

} // namespace


auto neighbor_sum_distribution(std::span<const double> p) -> std::vector<double>
{
    auto p2 = convolve(p, p);
    auto p4 = convolve(p2, p2);
    return convolve(p4, p4);
}

auto uniform_map(const SumRule& rule) -> std::vector<State>
{
    auto table = Table{rule};
    auto result = std::vector<State>(table.states());
    for (int v=0; v<table.states(); ++v)
        result[v] = static_cast<State>(table.next(v, 8 * v));
    return result;
}

auto mean_field_step(const SumRule& rule, std::span<const double> p) -> MeanFieldStep
{
    auto table = Table{rule};
    if (p.size() != size_t(table.states()))
        throw std::invalid_argument("mean_field_step: one share per state is needed");
    return step(table, p);
}

auto mean_field_series(const SumRule& rule, std::span<const double> p0, uint32_t steps)
    -> MeanFieldSeries
{
    auto table = Table{rule};
    if (p0.size() != size_t(table.states()))
        throw std::invalid_argument("mean_field_series: one share per state is needed");
    return series(table, p0, steps);
}

auto rule_features(const SumRule& rule, const FeatureOptions& options) -> Record
{
    auto table = Table{rule};
    auto n = table.states();
    auto max_sum = table.max_sum();
    auto record = Record{};

    // Table statistics.
    auto entries = std::vector<State>(
        rule.map9.begin(),
        rule.map9.begin() + required_map_size(rule.state_count, rule.count_self, 9));
    record.set("rule_nochange",
               static_cast<double>(std::ranges::count(entries, NoChange)) / entries.size());
    auto concordant = 0., discordant = 0.;
    for (size_t i=0; i<entries.size(); ++i)
        for (size_t j=i+1; j<entries.size(); ++j)
            if (entries[i] != NoChange && entries[j] != NoChange)
            {
                if (entries[i] < entries[j])
                    ++concordant;
                else if (entries[i] > entries[j])
                    ++discordant;
            }
    record.set("rule_monotone", concordant + discordant > 0
        ? (concordant - discordant) / (concordant + discordant) : NaN);

    // Uniform fields.
    auto g = std::vector<int>(n);
    for (int v=0; v<n; ++v)
        g[v] = table.next(v, 8 * v);
    auto transient = std::vector<int64_t>(n), period = std::vector<int64_t>(n);
    for (int v=0; v<n; ++v)
    {
        auto first = std::vector<int>(n, -1);
        auto x = v;
        for (int t=0; ; ++t, x=g[x])
            if (first[x] >= 0)
            {
                transient[v] = first[x];
                period[v] = t - first[x];
                break;
            }
            else
                first[x] = t;
    }
    auto fixed = std::vector<bool>(n);
    auto lcm = int64_t{1};
    for (int v=0; v<n; ++v)
    {
        fixed[v] = g[v] == v;
        lcm = std::lcm(lcm, period[v]);
    }
    record.set("uniform_next", as_doubles(g));
    record.set("uniform_transient", as_doubles(transient));
    record.set("uniform_period", as_doubles(period));
    record.set("uniform_fixed", static_cast<int64_t>(std::ranges::count(fixed, true)));
    record.set("uniform_period_lcm", lcm);

    // Seeds on fixed backgrounds, in one step.
    auto birth_min = std::vector<double>(n, NaN), birth_share = std::vector<double>(n, NaN);
    auto stays = std::vector<double>(n, NaN), growth = std::vector<double>(n, NaN);
    for (int v=0; v<n && n>1; ++v)
    {
        if (!fixed[v])
            continue;
        // Offsets (sum of the defects' differences from v) reachable with j defects,
        // indexed by offset + max_sum.
        auto one = std::vector<bool>(2 * max_sum + 1, false);
        for (int w=0; w<n; ++w)
            if (w != v)
                one[w - v + max_sum] = true;
        auto reach = one;
        auto pairs = 0., births = 0.;
        birth_min[v] = 0;
        for (int j=1; j<=8; ++j)
        {
            if (j > 1)
            {
                auto next = std::vector<bool>(reach.size(), false);
                for (size_t a=0; a<reach.size(); ++a)
                    if (reach[a])
                        for (size_t b=0; b<one.size(); ++b)
                            if (one[b])
                            {
                                auto o = static_cast<int>(a + b) - 2 * max_sum;
                                if (o >= -max_sum && o <= max_sum)
                                    next[o + max_sum] = true;
                            }
                reach = std::move(next);
            }
            for (int o=-max_sum; o<=max_sum; ++o)
                if (reach[o + max_sum])
                {
                    ++pairs;
                    if (table.next(v, 8 * v + o) != v)
                    {
                        ++births;
                        if (birth_min[v] == 0)
                            birth_min[v] = j;
                    }
                }
        }
        birth_share[v] = births / pairs;

        auto kept = 0., grown = 0.;
        for (int w=0; w<n; ++w)
            if (w != v)
            {
                if (table.next(w, 8 * v) == w)
                    ++kept;
                grown += (table.next(w, 8 * v) != v ? 1. : 0.)
                       + 8. * (table.next(v, 7 * v + w) != v ? 1. : 0.);
            }
        stays[v] = kept / (n - 1);
        growth[v] = grown / (n - 1);
    }
    record.set("seed_birth_min", birth_min);
    record.set("seed_birth_share", birth_share);
    record.set("defect_stays", stays);
    record.set("mf_growth", growth);

    // Mean-field starts: vertices, near-vertex points, the centre, random points.
    auto starts = std::vector<std::vector<double>>{};
    for (int v=0; v<n; ++v)
    {
        auto p = std::vector<double>(n, 0.);
        p[v] = 1;
        starts.push_back(std::move(p));
    }
    for (int v=0; v<n; ++v)
    {
        auto p = std::vector<double>(n, n > 1 ? options.near_vertex / (n - 1) : 0.);
        p[v] = n > 1 ? 1 - options.near_vertex : 1;
        starts.push_back(std::move(p));
    }
    starts.emplace_back(n, 1. / n);
    for (uint32_t k=0; k<options.random_starts; ++k)
    {
        auto p = std::vector<double>(n);
        for (int i=0; i<n; ++i)
        {
            auto bits = counter_random(0, RngStream::RuleAnalysis, uint64_t{k} * n + i);
            auto u = (static_cast<double>(bits >> 11) + 1) * 0x1p-53;    // (0, 1]
            p[i] = -std::log(u);
        }
        auto total = std::accumulate(p.begin(), p.end(), 0.);
        for (auto& x : p)
            x /= total;
        starts.push_back(std::move(p));
    }

    auto kind = std::vector<double>{}, per = std::vector<double>{};
    auto ent = std::vector<double>{}, act = std::vector<double>{}, mem = std::vector<double>{};
    auto centre_end = std::vector<double>{};
    for (size_t i=0; i<starts.size(); ++i)
    {
        auto s = series(table, starts[i], options.steps);
        auto end = classify(s, options);
        kind.push_back(static_cast<double>(end.kind));
        per.push_back(static_cast<double>(end.period));
        ent.push_back(end.entropy);
        act.push_back(end.activity);
        mem.push_back(end.memory);
        if (i == size_t(2 * n))
            centre_end = s.shares.back();
    }

    auto still = std::vector<double>(n), still_mf = std::vector<double>(n);
    auto end_sums = neighbor_sum_distribution(centre_end);
    for (int v=0; v<n; ++v)
    {
        auto count = 0., weight = 0.;
        for (int s=0; s<=max_sum; ++s)
            if (table.next(v, s) == v)
            {
                ++count;
                weight += end_sums[s];
            }
        still[v] = count / (max_sum + 1);
        still_mf[v] = weight;
    }
    record.set("still_share", still);
    record.set("still_share_mf", still_mf);

    record.set("mf_kind", kind);
    record.set("mf_period", per);
    record.set("mf_entropy", ent);
    record.set("mf_activity", act);
    record.set("mf_memory", mem);
    return record;
}

} // namespace ca::analysis
