/** @file
 * @brief Tests of the rule pre-analysis.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/rule_analysis.hpp"

#include "ca/rng.hpp"
#include "ca/rule_code.hpp"
#include "ca/step.hpp"

#include <gtest/gtest.h>

#include <cmath>
#include <format>
#include <variant>


namespace {

using namespace ca::analysis;

auto list(const ca::Record& r, std::string_view name) -> std::vector<double>
{
    const auto* v = r.find(name);
    EXPECT_NE(v, nullptr) << name;
    return v ? std::get<std::vector<double>>(*v) : std::vector<double>{};
}

auto scalar(const ca::Record& r, std::string_view name) -> double
{
    const auto* v = r.find(name);
    EXPECT_NE(v, nullptr) << name;
    if (!v)
        return 0;
    if (const auto* i = std::get_if<int64_t>(v))
        return static_cast<double>(*i);
    return std::get<double>(*v);
}

auto same_or_nan(double a, double b) -> bool
{ return (std::isnan(a) && std::isnan(b)) || std::abs(a - b) < 1e-12; }

// A random rule with every entry uniform over the states and NoChange.
auto random_rule(uint8_t n, bool count_self, uint64_t seed) -> ca::SumRule
{
    auto rule = ca::SumRule{.state_count = n, .count_self = count_self};
    auto size = ca::required_map_size(n, count_self, 9);
    for (size_t i=0; i<size; ++i)
    {
        auto x = ca::uniform_below(ca::counter_random(seed, ca::RngStream::RuleSample, i), n + 1u);
        rule.map9.push_back(x == n ? ca::NoChange : static_cast<ca::State>(x));
    }
    return rule;
}

} // namespace


TEST(RuleAnalysis, LifeUniformMapAndFeatures)
{
    auto life = ca::parse_rule_code("2n:00-100000");
    EXPECT_EQ(uniform_map(life), (std::vector<ca::State>{0, 0}));

    auto f = rule_features(life);
    EXPECT_EQ(list(f, "uniform_next"), (std::vector<double>{0, 0}));
    EXPECT_EQ(list(f, "uniform_transient"), (std::vector<double>{0, 1}));
    EXPECT_EQ(list(f, "uniform_period"), (std::vector<double>{1, 1}));
    EXPECT_EQ(scalar(f, "uniform_fixed"), 1);
    EXPECT_EQ(scalar(f, "uniform_period_lcm"), 1);
    EXPECT_DOUBLE_EQ(scalar(f, "rule_nochange"), 1. / 9);

    // On the blank background, birth needs 3 live neighbors.
    EXPECT_EQ(list(f, "seed_birth_min")[0], 3);
    EXPECT_TRUE(std::isnan(list(f, "seed_birth_min")[1]));
    // An isolated live cell dies; a sparse density grows by 0 at first order
    // (a dead cell next to one live cell stays dead).
    EXPECT_EQ(list(f, "defect_stays")[0], 0);
    EXPECT_EQ(list(f, "mf_growth")[0], 0);
    // Live cells stay at 2 and 3 neighbors, dead cells everywhere but 3.
    EXPECT_DOUBLE_EQ(list(f, "still_share")[1], 2. / 9);
    EXPECT_DOUBLE_EQ(list(f, "still_share")[0], 8. / 9);
}

TEST(RuleAnalysis, LifeMeanFieldStep)
{
    // Neighbor sums ~ Bin(8, 1/2): P(2) = 28/256, P(3) = 56/256. Live cells stay at
    // 2 and 3, dead cells are born at 3.
    auto life = ca::parse_rule_code("2n:00-100000");
    auto p = std::vector<double>{0.5, 0.5};
    auto s = mean_field_step(life, p);
    EXPECT_DOUBLE_EQ(s.shares[1], 0.5 * 84 / 256 + 0.5 * 56 / 256);
    EXPECT_DOUBLE_EQ(s.shares[0] + s.shares[1], 1);
    EXPECT_DOUBLE_EQ(s.activity, 0.5 * 172 / 256 + 0.5 * 56 / 256);

    auto sums = neighbor_sum_distribution(p);
    ASSERT_EQ(sums.size(), 9u);
    EXPECT_DOUBLE_EQ(sums[3], 56. / 256);
}

TEST(RuleAnalysis, ParityForgets)
{
    // The next state is the parity of the neighbor sum: the own state is forgotten,
    // and p' = (1 - (1 - 2p)^8) / 2 tends to 1/2.
    auto parity = ca::parse_rule_code("2n:010101010");
    auto s = mean_field_series(parity, std::vector<double>{0.7, 0.3}, 20);
    EXPECT_NEAR(s.shares.back()[1], 0.5, 1e-12);
    EXPECT_NEAR(s.shares[1][1], (1 - std::pow(1 - 2 * 0.3, 8)) / 2, 1e-15);
    for (auto m : s.memory)
        EXPECT_NEAR(m, 0, 1e-12);

    auto f = rule_features(parity);
    auto kind = list(f, "mf_kind");
    auto centre = 2 * 2;
    EXPECT_EQ(kind[centre], static_cast<double>(SeriesKind::Fixed));
    EXPECT_NEAR(list(f, "mf_entropy")[centre], 1, 1e-12);
    EXPECT_NEAR(list(f, "mf_activity")[centre], 0.5, 1e-12);
    EXPECT_EQ(list(f, "mf_kind").size(), 2u * 2 + 5);
}

TEST(RuleAnalysis, MajorityNeedsSeveralDefects)
{
    // Sums 0..6 -> 0, 7..9 -> 1, 10..16 -> 2: on background 0, birth needs four
    // defects of state 2 (sum 8); on background 1, two defects of the same state.
    auto f = rule_features(ca::parse_rule_code("3n:00000001112222222"));
    EXPECT_EQ(list(f, "seed_birth_min"), (std::vector<double>{4, 2, 4}));
    EXPECT_EQ(scalar(f, "uniform_fixed"), 3);
    EXPECT_DOUBLE_EQ(scalar(f, "rule_monotone"), 1);
    EXPECT_DOUBLE_EQ(scalar(ca::analysis::rule_features(ca::parse_rule_code("2n:111110000")),
                            "rule_monotone"), -1);
}

TEST(RuleAnalysis, BlinkingBackground)
{
    // f(0) = 1 and f(8) = 0: blank fields alternate between 0 and 1.
    auto f = rule_features(ca::parse_rule_code("2n:1-------0"));
    EXPECT_EQ(list(f, "uniform_next"), (std::vector<double>{1, 0}));
    EXPECT_EQ(list(f, "uniform_period"), (std::vector<double>{2, 2}));
    EXPECT_EQ(scalar(f, "uniform_period_lcm"), 2);
    EXPECT_EQ(scalar(f, "uniform_fixed"), 0);
    EXPECT_TRUE(std::isnan(list(f, "seed_birth_min")[0]));
    // The vertices alternate: a mean-field cycle of period 2.
    EXPECT_EQ(list(f, "mf_kind")[0], static_cast<double>(SeriesKind::Cycle));
    EXPECT_EQ(list(f, "mf_period")[0], 2);
}

TEST(RuleAnalysis, GrowthIsTheLinearization)
{
    for (uint8_t n=2; n<=5; ++n)
        for (bool self : {false, true})
            for (uint64_t seed=0; seed<20; ++seed)
            {
                auto rule = random_rule(n, self, seed);
                auto f = rule_features(rule);
                auto growth = list(f, "mf_growth");
                for (int v=0; v<n; ++v)
                {
                    if (std::isnan(growth[v]))
                        continue;
                    constexpr auto eps = 1e-7;
                    auto p = std::vector<double>(n, eps / (n - 1));
                    p[v] = 1 - eps;
                    auto s = mean_field_step(rule, p);
                    EXPECT_NEAR((1 - s.shares[v]) / eps, growth[v], 1e-4)
                        << ca::rule_code(rule) << " v=" << v;
                }
            }
}

TEST(RuleAnalysis, MeanFieldMatchesOneStep)
{
    // A field of independent cells with shares p, stepped once: shares, activity and
    // memory as measured match the mean field within statistical tolerance.
    constexpr auto side = uint16_t{512};
    auto size = ca::Size{side, side};
    auto cells = size.cell_count();
    for (uint8_t n=2; n<=5; ++n)
        for (bool self : {false, true})
            for (uint64_t seed=0; seed<3; ++seed)
            {
                auto rule = random_rule(n, self, 100 + seed);
                auto p = std::vector<double>(n);
                auto total = 0.;
                for (int i=0; i<n; ++i)
                    total += p[i] = 1 + ca::uniform_below(
                        ca::counter_random(seed, ca::RngStream::Damage, i), 4);
                for (auto& x : p)
                    x /= total;

                auto in = std::vector<ca::State>(cells), out = std::vector<ca::State>(cells);
                for (size_t c=0; c<cells; ++c)
                {
                    auto u = static_cast<double>(ca::counter_random(
                        seed, ca::RngStream::InitialState, c) >> 11) * 0x1p-53;
                    auto s = 0;
                    for (auto acc = p[0]; u >= acc && s + 1 < n; acc += p[++s]) {}
                    in[c] = static_cast<ca::State>(s);
                }
                ca::step(out, in, size, rule, ca::Topology::Torus);

                auto joint = std::vector<double>(size_t(n) * n, 0.);
                for (size_t c=0; c<cells; ++c)
                    joint[in[c] * n + out[c]] += 1. / cells;
                auto pin = std::vector<double>(n, 0.), pout = std::vector<double>(n, 0.);
                auto activity = 0.;
                for (int a=0; a<n; ++a)
                    for (int b=0; b<n; ++b)
                    {
                        pin[a] += joint[a * n + b];
                        pout[b] += joint[a * n + b];
                        if (a != b)
                            activity += joint[a * n + b];
                    }
                auto mi = 0., h = 0.;
                for (int a=0; a<n; ++a)
                {
                    if (pin[a] > 0)
                        h -= pin[a] * std::log2(pin[a]);
                    for (int b=0; b<n; ++b)
                        if (auto j = joint[a * n + b]; j > 0)
                            mi += j * std::log2(j / (pin[a] * pout[b]));
                }

                auto predicted = mean_field_step(rule, pin);
                auto what = std::format("{} p0={}", ca::rule_code(rule), p[0]);
                for (int b=0; b<n; ++b)
                    EXPECT_NEAR(pout[b], predicted.shares[b], 0.006) << what;
                EXPECT_NEAR(activity, predicted.activity, 0.006) << what;
                if (h > 0.1)
                {
                    EXPECT_NEAR(mi / h, predicted.memory, 0.02) << what;
                }
            }
}

TEST(RuleAnalysis, FlipReversesStates)
{
    for (uint8_t n=2; n<=5; ++n)
        for (bool self : {false, true})
            for (uint64_t seed=0; seed<10; ++seed)
            {
                auto rule = random_rule(n, self, 1000 + seed);
                auto a = rule_features(rule), b = rule_features(ca::flip(rule));
                EXPECT_DOUBLE_EQ(scalar(a, "rule_nochange"), scalar(b, "rule_nochange"));
                EXPECT_EQ(scalar(a, "uniform_fixed"), scalar(b, "uniform_fixed"));
                EXPECT_EQ(scalar(a, "uniform_period_lcm"), scalar(b, "uniform_period_lcm"));
                for (auto name : {"uniform_transient", "uniform_period", "seed_birth_min",
                                  "seed_birth_share", "defect_stays", "mf_growth",
                                  "still_share"})
                {
                    auto x = list(a, name), y = list(b, name);
                    for (int v=0; v<n; ++v)
                        EXPECT_TRUE(same_or_nan(x[v], y[n - 1 - v]))
                            << ca::rule_code(rule) << ' ' << name << " v=" << v;
                }
                auto x = list(a, "uniform_next"), y = list(b, "uniform_next");
                for (int v=0; v<n; ++v)
                    EXPECT_EQ(x[v], n - 1 - y[n - 1 - v]);
                // The centre is its own flip.
                auto centre = 2 * n;
                EXPECT_NEAR(list(a, "mf_activity")[centre], list(b, "mf_activity")[centre], 1e-9);
                EXPECT_NEAR(list(a, "mf_memory")[centre], list(b, "mf_memory")[centre], 1e-9);
            }
}
