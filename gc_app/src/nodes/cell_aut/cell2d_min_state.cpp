/** @file
 * @brief Legacy stepping of the cell2d node for rules with min_state != 0.
 *
 * Copyright (C) 2025-2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve.mail.ru>
 */

#include "cell2d_min_state.hpp"

#include <cassert>
#include <stdexcept>


namespace gc_app::cell_aut {

using namespace gc_types;

namespace {

constexpr int8_t NoChange = -128;

template <int NeighborhoodSize>
class RtRules final
{
public:
    RtRules(
        uint8_t state_count,
        int8_t min_state,
        const std::vector<int8_t>& m):
    state_count_{state_count},
    min_state_{min_state},
    min_sum_{min_state*NeighborhoodSize},
    max_sum_{min_sum_ + (state_count_-1)*NeighborhoodSize},
    m_{m.data() - min_sum_}
    {}

    auto operator()(int8_t value, int16_t sum) const -> int8_t
    {
        if (sum < min_sum_ || sum > max_sum_)
            throw std::out_of_range("Sum of cell values is out of range");
        auto mapped = m_[sum];
        return mapped == NoChange? value: mapped;
    }

private:
    uint8_t state_count_;
    int8_t min_state_;
    int min_sum_;
    int max_sum_;
    const int8_t* m_;
};

constexpr struct Tor_Tag final {} Tor{};
constexpr struct Rect_Tag final {} Rect{};

template <bool count_self>
auto advance_impl(
    Tor_Tag,
    std::bool_constant<count_self>,
    I8Image& out,
    const I8Image& in,
    const Cell2dRules& rules) -> void
{
    assert(out.size == in.size);
    auto h = in.size.height;
    auto w = in.size.width;
    if (h == 0 || w == 0)
        return;
    auto const* src = in.data.data();
    auto* dst = out.data.data();

    auto line = [&](auto* cells, size_t y)
    {
        return cells + y*w;
    };

    auto n_sum = [](auto const* prev, auto const* cur, auto const* next)
        -> int16_t
    {
        if constexpr(count_self)
            return
                prev[0] + prev[1] + prev[2] +
                 cur[0] +  cur[1] +  cur[2] +
                next[0] + next[1] + next[2];
        else
            return
                prev[0] + prev[1] + prev[2] +
                 cur[0] +            cur[2] +
                next[0] + next[1] + next[2];
    };

    auto n_sum_l = [&](auto const* prev, auto const* cur, auto const* next)
        -> int16_t
    {
        if constexpr(count_self)
            return
                prev[w-1] + prev[0] + prev[1] +
                 cur[w-1] +  cur[0] +  cur[1] +
                next[w-1] + next[0] + next[1];
        else
            return
                prev[w-1] + prev[0] + prev[1] +
                 cur[w-1] +            cur[1] +
                next[w-1] + next[0] + next[1];
    };

    auto n_sum_r = [w](auto const* prev, auto const* cur, auto const* next)
        -> int16_t
    {
        if constexpr(count_self)
            return
                prev[w-2] + prev[w-1] + prev[0] +
                 cur[w-2] +  cur[w-1] +  cur[0] +
                next[w-2] + next[w-1] + next[0];
        else
            return
                prev[w-2] + prev[w-1] + prev[0] +
                 cur[w-2] +              cur[0] +
                next[w-2] + next[w-1] + next[0];
    };

    auto rtr9 = RtRules<9>(
        rules.state_count, rules.min_state, rules.map9);

    auto const* prev_line = line(src, h-1);
    auto const* cur_line = line(src, 0);
    for (size_t y=0; y<h; ++y)
    {
        auto const* next_line = line(src, (y+1)%h);
        auto* dst_line = line(dst, y);
        dst_line[0] =
            rtr9(cur_line[0], n_sum_l(prev_line, cur_line, next_line));
        for (size_t x=0; x+2<w; ++x)
        {
            auto s = n_sum(prev_line+x, cur_line+x, next_line+x);
            dst_line[x+1] = rtr9(cur_line[x+1], s);
        }
        dst_line[w-1] =
            rtr9(cur_line[w-1], n_sum_r(prev_line, cur_line, next_line));
        prev_line = cur_line;
        cur_line = next_line;
    }
}

template <bool count_self>
auto advance_impl(
    Rect_Tag,
    std::bool_constant<count_self>,
    I8Image& out,
    const I8Image& in,
    const Cell2dRules& rules) -> void
{
    assert(out.size == in.size);
    auto h = in.size.height;
    auto w = in.size.width;
    if (h < 2 || w < 2)
        return;
    auto const* src = in.data.data();
    auto* dst = out.data.data();

    auto line = [&](auto* cells, size_t y)
    {
        return cells + y*w;
    };

    auto n_sum = [](auto const* prev, auto const* cur, auto const* next)
        -> int16_t
    {
        if constexpr(count_self)
            return
                prev[-1] + prev[0] + prev[1] +
                 cur[-1] +  cur[0] +  cur[1] +
                next[-1] + next[0] + next[1];
        else
            return
                prev[-1] + prev[0] + prev[1] +
                 cur[-1] +            cur[1] +
                next[-1] + next[0] + next[1];
    };

    auto n_sum_t = [&](auto const* cur, auto const* next)
        -> int16_t
    {
        if constexpr(count_self)
            return
                 cur[-1] +  cur[0] +  cur[1] +
                next[-1] + next[0] + next[1];
        else
            return
                 cur[-1] +            cur[1] +
                next[-1] + next[0] + next[1];
    };

    auto n_sum_b = [&](auto const* prev, auto const* cur)
        -> int16_t
    {
        if constexpr(count_self)
            return
                prev[-1] + prev[0] + prev[1] +
                 cur[-1] +  cur[0] +  cur[1];
        else
            return
                prev[-1] + prev[0] + prev[1] +
                 cur[-1] +            cur[1];
    };

    auto n_sum_l = [&](auto const* prev, auto const* cur, auto const* next)
        -> int16_t
    {
        if constexpr(count_self)
            return
                prev[0] + prev[1] +
                 cur[0] +  cur[1] +
                next[0] + next[1];
        else
            return
                prev[0] + prev[1] +
                           cur[1] +
                next[0] + next[1];
    };

    auto n_sum_lt = [&](auto const* cur, auto const* next)
        -> int16_t
    {
        if constexpr(count_self)
            return
                 cur[0] + cur[1] +
                next[0] + next[1];
        else
            return
                           cur[1] +
                next[0] + next[1];
    };

    auto n_sum_lb = [&](auto const* prev, auto const* cur)
        -> int16_t
    {
        if constexpr(count_self)
            return
                prev[0] + prev[1] +
                 cur[0] +  cur[1];
        else
            return
                prev[0] + prev[1] +
                           cur[1];
    };

    auto n_sum_r = [w](auto const* prev, auto const* cur, auto const* next)
        -> int16_t
    {
        if constexpr(count_self)
            return
                prev[w-2] + prev[w-1] +
                 cur[w-2] +  cur[w-1] +
                next[w-2] + next[w-1];
        else
            return
                prev[w-2] + prev[w-1] +
                 cur[w-2] +           +
                next[w-2] + next[w-1];
    };

    auto n_sum_rt = [&](auto const* cur, auto const* next)
        -> int16_t
    {
        if constexpr(count_self)
            return
                 cur[w-2] +  cur[w-1] +
                next[w-2] + next[w-1];
        else
            return
                 cur[w-2] +           +
                next[w-2] + next[w-1];
    };

    auto n_sum_rb = [&](auto const* prev, auto const* cur)
        -> int16_t
    {
        if constexpr(count_self)
            return
                prev[w-2] + prev[w-1] +
                 cur[w-2] +  cur[w-1];
        else
            return
                prev[w-2] + prev[w-1] +
                 cur[w-2];
    };

    auto rtr9 = RtRules<9>(
        rules.state_count, rules.min_state, rules.map9);
    auto rtr6 = RtRules<6>(
        rules.state_count, rules.min_state, rules.map6);
    auto rtr4 = RtRules<4>(
        rules.state_count, rules.min_state, rules.map4);

    auto const* prev_line = line(src, 0);
    auto const* cur_line = prev_line;
    {
        auto const* next_line = line(src, 1);
        auto* dst_line = line(dst, 0);
        dst_line[0] =
            rtr4(cur_line[0], n_sum_lt(cur_line, next_line));
        for (size_t x=1; x+1<w; ++x)
        {
            dst_line[x] =
                rtr6(cur_line[x], n_sum_t(cur_line+x, next_line+x));
        }
        dst_line[w-1] =
            rtr4(cur_line[w-1], n_sum_rt(cur_line, next_line));
        prev_line = cur_line;
        cur_line = next_line;
    }
    for (size_t y=1; y+1<h; ++y)
    {
        auto const* next_line = line(src, (y+1));
        auto* dst_line = line(dst, y);
        dst_line[0] =
            rtr6(cur_line[0], n_sum_l(prev_line, cur_line, next_line));
        for (size_t x=1; x+1<w; ++x)
        {
            dst_line[x] = rtr9(
                cur_line[x],
                n_sum(prev_line+x, cur_line+x, next_line+x));
        }
        dst_line[w-1] =
            rtr6(cur_line[w-1], n_sum_r(prev_line, cur_line, next_line));
        prev_line = cur_line;
        cur_line = next_line;
    }
    {
        auto* dst_line = line(dst, h-1);
        dst_line[0] =
            rtr4(cur_line[0], n_sum_lb(prev_line, cur_line));
        for (size_t x=1; x+1<w; ++x)
        {
            dst_line[x] =
                rtr6(cur_line[x], n_sum_b(prev_line+x, cur_line+x));
        }
        dst_line[w-1] =
            rtr4(cur_line[w-1], n_sum_rb(prev_line, cur_line));
    }
}

} // anonymous namespace


auto advance_with_min_state(
    I8Image& out, const I8Image& in, const Cell2dRules& rules) -> void
{
    auto on_count_self = [&](auto shape, auto count_self)
    {
        advance_impl(shape, count_self, out, in, rules);
    };

    auto on_shape = [&](auto shape)
    {
        if (rules.count_self)
            on_count_self(shape, std::true_type{});
        else
            on_count_self(shape, std::false_type{});
    };

    if (rules.tor)
        on_shape(Tor);
    else
        on_shape(Rect);
}

} // namespace gc_app::cell_aut
