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
#include <array>
#include <cmath>
#include <limits>
#include <map>
#include <mutex>
#include <numeric>
#include <set>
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
    // MI <= H; near a vertex both are roundoff-sized, so the ratio is clamped and taken as
    // 1 below a tiny entropy.
    result.memory = h > 1e-12 ? std::min(1., mi / h) : 1.;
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
    double activity_norm{};
};

auto sumsq(std::span<const double> p) -> double
{
    auto r = 0.;
    for (auto x : p)
        r += x * x;
    return r;
}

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
        result.activity_norm = NaN;
        return result;
    }
    auto noise = 0.;
    for (size_t t=last - window; t<last; ++t)
    {
        result.entropy += entropy(s.shares[t + 1]);
        result.activity += s.activity[t];
        result.memory += s.memory[t];
        noise += 1 - sumsq(s.shares[t]);
    }
    result.entropy /= window;
    result.activity /= window;
    result.memory /= window;
    noise /= window;
    // As the chaotic dull test: activity over that of noise with the same
    // shares, 1 - sum of squared shares (means over the window).
    result.activity_norm = noise > 1e-12 ? result.activity / noise : NaN;
    return result;
}

auto as_doubles(const auto& values) -> std::vector<double>
{ return {values.begin(), values.end()}; }

// A uniform random double in (0, 1], from the RuleAnalysis stream.
auto unit_random(uint64_t seed, uint64_t counter) -> double
{
    auto bits = counter_random(seed, RngStream::RuleAnalysis, counter);
    return (static_cast<double>(bits >> 11) + 1) * 0x1p-53;
}

// Seeds of the RuleAnalysis stream, one per use.
constexpr uint64_t random_start_seed = 0;
constexpr uint64_t tile_seed = 1;
constexpr uint64_t jitter_seed = 2;
constexpr uint64_t perturbation_seed = 3;

// A point uniform on the simplex (flat Dirichlet), from counters first..first+n-1.
auto random_simplex_point(int n, uint64_t seed, uint64_t first) -> std::vector<double>
{
    auto p = std::vector<double>(n);
    for (int i=0; i<n; ++i)
        p[i] = -std::log(unit_random(seed, first + i));
    auto total = std::accumulate(p.begin(), p.end(), 0.);
    for (auto& x : p)
        x /= total;
    return p;
}

// Whether a fixed point `end` of the mean field is stable: 1 if every one of n
// perturbations (towards seeded random points of the simplex) shrinks to at
// most half within `steps`, -1 if one grows at least twofold, 0 otherwise.
auto fixed_point_stability(const Table& table, std::span<const double> end, uint32_t steps,
                           uint64_t start_index) -> double
{
    constexpr auto eps = 1e-4;
    auto n = table.states();
    auto all_shrink = true;
    for (int d=0; d<n; ++d)
    {
        auto q = random_simplex_point(
            n, perturbation_seed, (start_index * n + d) * static_cast<uint64_t>(n));
        auto p = std::vector<double>(n);
        for (int i=0; i<n; ++i)
            p[i] = (1 - eps) * end[i] + eps * q[i];
        auto d0 = distance(p, end);
        if (d0 == 0)
            continue;
        auto s = series(table, p, steps);
        auto ratio = distance(s.shares.back(), end) / d0;
        if (ratio >= 2)
            return -1;
        all_shrink = all_shrink && ratio <= 0.5;
    }
    return all_shrink ? 1 : 0;
}

// Periodic patterns given by an a x b tile (row-major, unused cells 0).
struct Tile final
{
    int a{};
    int b{};
    std::array<State, 9> c{};

    auto at(int i, int j) const noexcept -> State
    { return c[((i % a + a) % a) * b + (j % b + b) % b]; }

    auto operator<=>(const Tile&) const = default;
};

auto translated(const Tile& t, int di, int dj) -> Tile
{
    auto r = t;
    for (int i=0; i<t.a; ++i)
        for (int j=0; j<t.b; ++j)
            r.c[i * t.b + j] = t.at(i + di, j + dj);
    return r;
}

auto same_up_to_translation(const Tile& x, const Tile& y) -> bool
{
    for (int di=0; di<x.a; ++di)
        for (int dj=0; dj<x.b; ++dj)
            if (translated(x, di, dj) == y)
                return true;
    return false;
}

// The smallest image of t under translations, reflections and rotations that
// keep its shape (a <= b; transposes only for a = b).
auto canonical(const Tile& t) -> Tile
{
    auto best = t;
    for (int sym=0; sym<(t.a == t.b ? 8 : 4); ++sym)
    {
        auto m = t;
        for (int i=0; i<t.a; ++i)
            for (int j=0; j<t.b; ++j)
            {
                auto si = (sym & 1) ? t.a - 1 - i : i;
                auto sj = (sym & 2) ? t.b - 1 - j : j;
                m.c[i * t.b + j] = (sym & 4) ? t.c[sj * t.b + si] : t.c[si * t.b + sj];
            }
        for (int di=0; di<t.a; ++di)
            for (int dj=0; dj<t.b; ++dj)
                best = std::min(best, translated(m, di, dj));
    }
    return best;
}

// Whether a and b are the smallest rectangular periods of t (so the pattern is
// not uniform and belongs to no smaller shape).
auto exact_shape(const Tile& t) -> bool
{
    return !(t.a > 1 && translated(t, 1, 0) == t) && !(t.b > 1 && translated(t, 0, 1) == t);
}

auto step_tile(const Table& table, const Tile& t) -> Tile
{
    auto r = t;
    for (int i=0; i<t.a; ++i)
        for (int j=0; j<t.b; ++j)
        {
            auto s = 0;
            for (int di=-1; di<=1; ++di)
                for (int dj=-1; dj<=1; ++dj)
                    if (di != 0 || dj != 0)
                        s += t.at(i + di, j + dj);
            r.c[i * t.b + j] = static_cast<State>(table.next(t.at(i, j), s));
        }
    return r;
}

struct TileSet final
{
    std::vector<Tile> tiles;    // one per class, shapes by size, then ascending
    bool exhaustive{true};
};

// The tile classes tested for N states within the budget (see rule_features);
// they do not depend on the rule, so they are computed once and cached.
auto tile_set(int n, uint32_t budget) -> const TileSet&
{
    static auto mutex = std::mutex{};
    static auto cache = std::map<std::pair<int, uint32_t>, TileSet>{};
    auto lock = std::lock_guard{mutex};
    if (auto it = cache.find({n, budget}); it != cache.end())
        return it->second;

    constexpr auto shapes = std::array<std::pair<int, int>, 5>{{{1, 2}, {1, 3}, {2, 2}, {2, 3}, {3, 3}}};
    auto result = TileSet{};
    auto left = static_cast<double>(budget);
    for (size_t k=0; k<shapes.size() && n>1; ++k)
    {
        auto [a, b] = shapes[k];
        auto cells = a * b;
        auto count = std::pow(static_cast<double>(n), cells);
        if (count <= left)
        {
            left -= count;
            auto t = Tile{.a = a, .b = b};
            for (auto code=uint64_t{0}; code<static_cast<uint64_t>(count); ++code)
            {
                auto x = code;
                for (int i=0; i<cells; ++i, x/=n)
                    t.c[i] = static_cast<State>(x % n);
                if (exact_shape(t) && canonical(t) == t)
                    result.tiles.push_back(t);
            }
            continue;
        }
        // Too many: seeded random tiles over 2 or 3 distinct states, the budget left
        // shared by this and the larger shapes.
        result.exhaustive = false;
        auto draws = static_cast<uint64_t>(left / static_cast<double>(shapes.size() - k));
        left -= static_cast<double>(draws);
        auto found = std::set<Tile>{};
        auto counter = uint64_t{k} << 40;
        for (uint64_t d=0; d<draws; ++d)
        {
            auto distinct = std::min(n, 2 + static_cast<int>(d % 2));
            auto states = std::vector<State>{};
            while (std::ssize(states) < distinct)
            {
                auto v = static_cast<State>(counter_random(tile_seed, RngStream::RuleAnalysis,
                                                           counter++) % n);
                if (std::ranges::find(states, v) == states.end())
                    states.push_back(v);
            }
            auto t = Tile{.a = a, .b = b};
            for (int i=0; i<cells; ++i)
                t.c[i] = states[counter_random(tile_seed, RngStream::RuleAnalysis, counter++)
                                % distinct];
            if (exact_shape(t))
                found.insert(canonical(t));
        }
        result.tiles.insert(result.tiles.end(), found.begin(), found.end());
    }
    return cache.emplace(std::pair{n, budget}, std::move(result)).first->second;
}

auto tile_text(const Tile& t, int n) -> std::string
{
    auto text = std::string{};
    for (int i=0; i<t.a; ++i)
    {
        if (i > 0)
            text += '/';
        for (int j=0; j<t.b; ++j)
        {
            if (n > 10 && j > 0)
                text += ',';
            text += std::to_string(t.c[i * t.b + j]);
        }
    }
    return text;
}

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

    // The rule in the background's frame: sum-based again only if g is the identity
    // or the reversal of the states.
    auto reversal = n > 1;
    for (int v=0; v<n; ++v)
        reversal = reversal && g[v] == n - 1 - v;
    auto monotone = record.find("rule_monotone");
    record.set("frame_monotone", reversal ? -std::get<double>(*monotone) : std::get<double>(*monotone));
    record.set("frame_flip", reversal ? std::get<double>(*record.find("rule_nochange")) : 0.);

    // Seeds on backgrounds on a cycle of g (fixed or not), in one step: a background
    // cell in state v should go to g(v).
    auto birth_min = std::vector<double>(n, NaN), birth_share = std::vector<double>(n, NaN);
    auto stays = std::vector<double>(n, NaN), growth = std::vector<double>(n, NaN);
    for (int v=0; v<n && n>1; ++v)
    {
        if (transient[v] != 0)
            continue;
        auto bg = g[v];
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
                    if (table.next(v, 8 * v + o) != bg)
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
                if (table.next(w, 8 * v) != bg)    // still a defect
                    ++kept;
                grown += (table.next(w, 8 * v) != bg ? 1. : 0.)
                       + 8. * (table.next(v, 7 * v + w) != bg ? 1. : 0.);
            }
        stays[v] = kept / (n - 1);
        growth[v] = grown / (n - 1);
    }
    record.set("seed_birth_min", birth_min);
    record.set("seed_birth_share", birth_share);
    record.set("defect_stays", stays);
    record.set("mf_growth", growth);

    // Mean-field starts: vertices, near- and far-from-vertex points, the centre
    // (jittered), random points.
    auto starts = std::vector<std::vector<double>>{};
    for (int v=0; v<n; ++v)
    {
        auto p = std::vector<double>(n, 0.);
        p[v] = 1;
        starts.push_back(std::move(p));
    }
    for (auto spread : {options.near_vertex, options.far_vertex})
        for (int v=0; v<n; ++v)
        {
            auto p = std::vector<double>(n, n > 1 ? spread / (n - 1) : 0.);
            p[v] = n > 1 ? 1 - spread : 1;
            starts.push_back(std::move(p));
        }
    {
        auto p = std::vector<double>(n, 1. / n);
        auto jitter = std::vector<double>(n);
        for (int i=0; i<n; ++i)
            jitter[i] = unit_random(jitter_seed, i);
        auto mean = std::accumulate(jitter.begin(), jitter.end(), 0.) / n;
        for (int i=0; i<n; ++i)
            p[i] += options.centre_jitter * (jitter[i] - mean);
        starts.push_back(std::move(p));
    }
    for (uint32_t k=0; k<options.random_starts; ++k)
        starts.push_back(random_simplex_point(n, random_start_seed, uint64_t{k} * n));

    auto kind = std::vector<double>{}, per = std::vector<double>{};
    auto ent = std::vector<double>{}, act = std::vector<double>{}, mem = std::vector<double>{};
    auto act_norm = std::vector<double>{}, stable = std::vector<double>{};
    auto vertex_ends = int64_t{0};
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
        act_norm.push_back(end.activity_norm);
        stable.push_back(end.kind == SeriesKind::Fixed && options.stability
            ? fixed_point_stability(table, s.shares.back(), options.steps, i) : NaN);
        if (i == size_t(3 * n))
            centre_end = s.shares.back();
        // A non-vertex start whose series ends on a uniform field (also a cycle of them).
        if (i >= size_t(n)
            && *std::max_element(s.shares.back().begin(), s.shares.back().end()) > 1 - 1e-6)
            ++vertex_ends;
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
    record.set("mf_activity_norm", act_norm);
    record.set("mf_stable", stable);

    // Over the non-vertex starts: how close the mean field gets to noise.
    auto memory_max = NaN, activity_min = NaN, activity_norm_min = NaN;
    for (size_t i=n; i<starts.size(); ++i)
    {
        memory_max = std::isnan(memory_max) ? mem[i] : std::max(memory_max, mem[i]);
        activity_min = std::isnan(activity_min) ? act[i] : std::min(activity_min, act[i]);
        if (!std::isnan(act_norm[i]))
            activity_norm_min = std::isnan(activity_norm_min)
                ? act_norm[i] : std::min(activity_norm_min, act_norm[i]);
    }
    record.set("mf_memory_max", memory_max);
    record.set("mf_activity_min", activity_min);
    record.set("mf_activity_norm_min", activity_norm_min);
    record.set("mf_vertex_ends", vertex_ends);

    // Periodic patterns (tilings).
    const auto& set = tile_set(n, options.tile_budget);
    auto n_still = int64_t{0}, n_periodic = int64_t{0};
    auto example = std::string{};
    for (const auto& t : set.tiles)
    {
        auto x = step_tile(table, t);
        if (x == t)
        {
            ++n_still;
            if (example.empty())
                example = tile_text(t, n);
            continue;
        }
        for (int q=1; q<=4; ++q, x=step_tile(table, x))
            if (same_up_to_translation(x, t))
            {
                ++n_periodic;
                break;
            }
    }
    auto n_tiles = static_cast<int64_t>(set.tiles.size());
    record.set("tiles", n_tiles);
    record.set("tiles_exhaustive", int64_t{set.exhaustive ? 1 : 0});
    record.set("tiles_still", n_still);
    record.set("tiles_periodic", n_periodic);
    record.set("tiles_still_share", n_tiles > 0 ? static_cast<double>(n_still) / n_tiles : NaN);
    record.set("tiles_periodic_share",
               n_tiles > 0 ? static_cast<double>(n_periodic) / n_tiles : NaN);
    record.set("tile_still_example", example);
    return record;
}

} // namespace ca::analysis
