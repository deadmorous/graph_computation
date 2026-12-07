/** @file
 * @brief Context entropy at several scales.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/metrics/context_entropy.hpp"

#include <cmath>
#include <format>
#include <stdexcept>


namespace ca::metrics {

namespace {

auto coarse_size(Size size) -> Size
{ return {size.width / 2, size.height / 2}; }

auto sum_clogc(std::span<const uint32_t> counts) -> int64_t
{
    auto result = int64_t{};
    for (auto c : counts)
        result += clogc(c);
    return result;
}

} // anonymous namespace


auto coarse_grain(
    std::span<const State> field, Size size, std::span<State> out) -> void
{
    auto cs = coarse_size(size);
    if (field.size() != size.cell_count() || out.size() != cs.cell_count())
        throw std::invalid_argument("coarse_grain: wrong field sizes");

    auto w = size_t{size.width};
    for (size_t y=0; y<cs.height; ++y)
        for (size_t x=0; x<cs.width; ++x)
        {
            const auto* p = field.data() + 2*y*w + 2*x;
            out[y * cs.width + x] = cell::block_majority(p[0], p[1], p[w], p[w+1]);
        }
}

auto clogc(uint64_t c) -> int64_t
{
    if (c <= 1)
        return 0;
    auto x = static_cast<double>(c);
    return std::llround(x * std::log2(x) * ClogcScale);
}

auto context_entropy_sums(
    std::span<const State> field, Size size, uint8_t state_count)
    -> ContextEntropySums
{
    if (field.size() != size.cell_count())
        throw std::invalid_argument("context_entropy: wrong field size");
    if (state_count < 2 || field.empty())
        return {};

    auto k = uint32_t{state_count};
    auto bins = cell::context_bin_count(k);
    auto joint = std::vector<uint32_t>(size_t{bins} * k, 0);
    auto marginal = std::vector<uint32_t>(bins, 0);

    auto w = size_t{size.width};
    auto h = size_t{size.height};
    for (size_t y=0; y<h; ++y)
    {
        const auto* cur = field.data() + y*w;
        const auto* up = field.data() + ((y + h - 1) % h) * w;
        for (size_t x=0; x<w; ++x)
        {
            auto xl = (x + w - 1) % w;
            auto xr = (x + 1) % w;
            auto bin = cell::context_bin(cur[xl], up[xl], up[x], up[xr], k, bins);
            ++joint[size_t{bin} * k + cur[x]];
            ++marginal[bin];
        }
    }
    return {.marginal = sum_clogc(marginal), .joint = sum_clogc(joint)};
}

auto context_entropy(
    const ContextEntropySums& sums, uint64_t cell_count, uint8_t state_count)
    -> double
{
    if (state_count < 2 || cell_count == 0)
        return 0;
    // H(X|C) = H(C,X) - H(C) = (sum m log m - sum j log j) / n
    auto h = static_cast<double>(sums.marginal - sums.joint) /
             (ClogcScale * static_cast<double>(cell_count));
    return std::max(0., h / std::log2(static_cast<double>(state_count)));
}

auto context_entropy(
    std::span<const State> field, Size size, uint8_t state_count) -> double
{
    return context_entropy(
        context_entropy_sums(field, size, state_count),
        field.size(), state_count);
}

auto finalize(const ContextEntropyCounters& c, const RunInfo& info, Record& record)
    -> void
{
    static constexpr const char* names[ContextEntropyCounters::ScaleCount] = {
        "ctx_entropy", "ctx_entropy_s2", "ctx_entropy_s4"
    };
    for (int s=0; s<ContextEntropyCounters::ScaleCount; ++s)
    {
        auto cells = c.sizes[s].cell_count();
        if (cells == 0)
            break;
        auto series = std::vector<double>(c.sums[s].size());
        for (size_t i=0; i<series.size(); ++i)
            series[i] = context_entropy(c.sums[s][i], cells, info.state_count);
        record.set(std::format("{}_final", names[s]), series.back());
        record.set(names[s], std::move(series));
    }
}


auto ContextEntropy::start(const RunInfo& info, std::span<const State>) -> void
{
    info_ = info;
    counters_ = {};
    auto size = info.size;
    for (int s=0; s<ScaleCount; ++s)
    {
        if (s > 0)
        {
            size = coarse_size(size);
            coarse_[s-1].resize(size.cell_count());
        }
        if (size.cell_count() == 0)
            break;
        counters_.sizes[s] = size;
        counters_.sums[s].assign(info.time_bins, {});
    }
}

auto ContextEntropy::step(
    uint32_t t, std::span<const State>, std::span<const State> cur) -> void
{
    // Sample the last frame of each time bin.
    auto bin = info_.time_bin(t);
    if (t != info_.step_count && info_.time_bin(t + 1) == bin)
        return;

    auto k = info_.state_count;
    auto field = cur;
    for (int s=0; s<ScaleCount; ++s)
    {
        auto size = counters_.sizes[s];
        if (size.cell_count() == 0)
            break;
        if (s > 0)
        {
            coarse_grain(field, counters_.sizes[s-1], coarse_[s-1]);
            field = coarse_[s-1];
        }
        counters_.sums[s][bin] = context_entropy_sums(field, size, k);
    }
}

auto ContextEntropy::finish(Record& record) const -> void
{ finalize(counters_, info_, record); }

} // namespace ca::metrics
