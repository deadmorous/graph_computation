/** @file
 * @brief Context entropy at several scales.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/metrics/context_entropy.hpp"

#include "ca/rng.hpp"

#include <array>
#include <cmath>
#include <format>
#include <stdexcept>


namespace ca::metrics {

namespace {

constexpr uint32_t MaxBins = 1u << 17;

auto coarse_size(Size size) -> Size
{ return {size.width / 2, size.height / 2}; }

// Sum of c*log2(c) over the counts, in bits.
auto sum_c_log_c(std::span<const uint32_t> counts) -> double
{
    auto result = 0.;
    for (auto c : counts)
        if (c > 1)
        {
            auto x = static_cast<double>(c);
            result += x * std::log2(x);
        }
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
            auto cells = std::array<State, 4>{p[0], p[1], p[w], p[w+1]};
            auto best = cells[0];
            auto best_count = 0;
            for (auto c : cells)
            {
                auto count = 0;
                for (auto d : cells)
                    count += c == d;
                // Strictly greater: on ties, the earlier cell wins.
                if (count > best_count)
                {
                    best = c;
                    best_count = count;
                }
            }
            out[y * cs.width + x] = best;
        }
}

auto context_entropy(
    std::span<const State> field, Size size, uint8_t state_count) -> double
{
    if (field.size() != size.cell_count())
        throw std::invalid_argument("context_entropy: wrong field size");
    if (state_count < 2 || field.empty())
        return 0;

    auto k = uint32_t{state_count};
    auto direct = uint64_t{k} * k * k * k * k <= MaxBins;
    auto context_bins = direct ? k * k * k * k : MaxBins / k;

    // joint[context * k + state], and the context marginal
    auto joint = std::vector<uint32_t>(size_t{context_bins} * k, 0);
    auto marginal = std::vector<uint32_t>(context_bins, 0);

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
            auto context = ((uint32_t{cur[xl]} * k + up[xl]) * k + up[x]) * k + up[xr];
            if (!direct)
                context = static_cast<uint32_t>(mix64(context) % context_bins);
            ++joint[size_t{context} * k + cur[x]];
            ++marginal[context];
        }
    }

    // H(X|C) = H(C,X) - H(C) = (sum m log m - sum j log j) / n
    auto n = static_cast<double>(field.size());
    auto h_cond = (sum_c_log_c(marginal) - sum_c_log_c(joint)) / n;
    return std::max(0., h_cond / std::log2(static_cast<double>(k)));
}


auto ContextEntropy::start(const RunInfo& info, std::span<const State>) -> void
{
    info_ = info;
    for (auto& v : values_)
        v.assign(info.time_bins, 0);
    auto size = info.size;
    for (auto& c : coarse_)
    {
        size = coarse_size(size);
        c.resize(size.cell_count());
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
    values_[0][bin] = context_entropy(cur, info_.size, k);

    auto field = cur;
    auto size = info_.size;
    for (int s=1; s<ScaleCount; ++s)
    {
        auto& coarse = coarse_[s-1];
        if (coarse.empty())
            break;
        coarse_grain(field, size, coarse);
        size = coarse_size(size);
        field = coarse;
        values_[s][bin] = context_entropy(field, size, k);
    }
}

auto ContextEntropy::finish(Record& record) const -> void
{
    static constexpr const char* names[ScaleCount] = {
        "ctx_entropy", "ctx_entropy_s2", "ctx_entropy_s4"
    };
    for (int s=0; s<ScaleCount; ++s)
    {
        if (s > 0 && coarse_[s-1].empty())
            break;
        record.set(std::format("{}_final", names[s]), values_[s].back());
        record.set(names[s], values_[s]);
    }
}

} // namespace ca::metrics
