/** @file
 * @brief Islands as initial states: enumeration and exact pre-runs.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca/init_islands.hpp"

#include "ca/rule_analysis.hpp"

#include <algorithm>
#include <array>
#include <charconv>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <format>
#include <limits>
#include <memory>
#include <numeric>
#include <stdexcept>
#include <unordered_map>
#include <tuple>
#include <utility>


namespace ca::init_islands {

namespace {

// ---- Patterns and the symmetries of the square --------------------------------

struct Pattern final
{
    uint32_t width{};
    uint32_t height{};
    std::vector<State> cells;

    auto operator==(const Pattern&) const noexcept -> bool = default;
};

/// The 8 symmetries of the square as integer matrices acting on (x, y)
/// measured from the box centre: {a, b, c, d} maps (x, y) to
/// (a x + b y, c x + d y). Indices 0..3 keep the box's orientation; 4..7 swap
/// width and height.
constexpr auto symmetries = std::array<std::array<int, 4>, 8>{{
    {1, 0, 0, 1},
    {-1, 0, 0, 1},
    {1, 0, 0, -1},
    {-1, 0, 0, -1},
    {0, 1, 1, 0},
    {0, -1, 1, 0},
    {0, 1, -1, 0},
    {0, -1, -1, 0}}};

auto apply(const std::array<int, 4>& m, int x, int y) -> std::pair<int, int>
{ return {m[0] * x + m[1] * y, m[2] * x + m[3] * y}; }

auto multiply(const std::array<int, 4>& a, const std::array<int, 4>& b) -> std::array<int, 4>
{
    return {a[0] * b[0] + a[1] * b[2], a[0] * b[1] + a[1] * b[3],
            a[2] * b[0] + a[3] * b[2], a[2] * b[1] + a[3] * b[3]};
}

auto symmetry_index(const std::array<int, 4>& m) -> int
{
    for (int s=0; s<8; ++s)
        if (symmetries[s] == m)
            return s;
    throw std::logic_error("ca::init_islands: not a symmetry of the square");
}

/// The inverse of an orthogonal matrix is its transpose.
auto inverse(const std::array<int, 4>& m) -> std::array<int, 4>
{ return {m[0], m[2], m[1], m[3]}; }

/// The pattern seen through symmetry `s` (about its box centre).
auto transform(uint32_t w, uint32_t h, const State* cells, int s) -> Pattern
{
    const auto& m = symmetries[s];
    auto result = s < 4 ? Pattern{w, h, {}} : Pattern{h, w, {}};
    result.cells.resize(size_t{w} * h);
    for (uint32_t y=0; y<h; ++y)
        for (uint32_t x=0; x<w; ++x)
        {
            auto [X, Y] = apply(m, int(2 * x) - int(w - 1), int(2 * y) - int(h - 1));
            auto xt = (X + int(result.width - 1)) / 2;
            auto yt = (Y + int(result.height - 1)) / 2;
            result.cells[size_t(yt) * result.width + xt] = cells[size_t(y) * w + x];
        }
    return result;
}


// ---- 128-bit hashes of patterns, free of position and symmetry ---------------

struct Hash final
{
    uint64_t hi{};
    uint64_t lo{};

    auto operator==(const Hash&) const noexcept -> bool = default;
    auto operator<(const Hash& that) const noexcept -> bool
    { return hi != that.hi ? hi < that.hi : lo < that.lo; }
};

auto mix64(uint64_t x) -> uint64_t
{
    // The finalizer of splitmix64.
    x += 0x9e3779b97f4a7c15ULL;
    x = (x ^ (x >> 30)) * 0xbf58476d1ce4e5b9ULL;
    x = (x ^ (x >> 27)) * 0x94d049bb133111ebULL;
    return x ^ (x >> 31);
}

constexpr auto seed_hi = uint64_t{0x243f6a8885a308d3ULL};
constexpr auto seed_lo = uint64_t{0x13198a2e03707344ULL};

/// Random keys of a cell's value at a position (Zobrist hashing): two 64-bit keys
/// per value 1 .. N-1 and position in a box of side at most `side`.
class Keys final
{
public:
    Keys(unsigned state_count, uint32_t side) :
        side_{side},
        keys_(size_t{state_count} * side * side)
    {
        for (size_t i=0; i<keys_.size(); ++i)
            keys_[i] = {mix64(i ^ seed_hi), mix64(i ^ seed_lo)};
    }

    auto side() const -> uint32_t
    { return side_; }

    auto at(State v, uint32_t x, uint32_t y) const -> const Hash&
    { return keys_[(size_t{v} * side_ + y) * side_ + x]; }

private:
    uint32_t side_;
    std::vector<Hash> keys_;
};

/// The hash of a pattern up to position and symmetry: the smallest of the hashes
/// of its 8 views, and the symmetry giving it. A view's hash adds, over the cells
/// other than 0, the random keys of the cell's value at its position in the
/// view's box (as `transform()` places it), plus a mixed key of the view's box
/// size.
struct CanonicalHash final
{
    Hash hash;
    int symmetry{};
};

auto canonical_hash(const Keys& keys, uint32_t w, uint32_t h, const State* cells)
    -> CanonicalHash
{
    if (w > keys.side() || h > keys.side())
        throw std::logic_error("ca::init_islands: a pattern larger than its keys");
    auto views = std::array<Hash, 8>{};
    auto add = [&](int s, State v, uint32_t x, uint32_t y) {
        const auto& k = keys.at(v, x, y);
        views[s].hi += k.hi;
        views[s].lo += k.lo;
    };
    for (uint32_t y=0; y<h; ++y)
        for (uint32_t x=0; x<w; ++x)
        {
            auto v = cells[size_t(y) * w + x];
            if (v == 0)
                continue;
            auto xr = w - 1 - x;
            auto yr = h - 1 - y;
            add(0, v, x, y);
            add(1, v, xr, y);
            add(2, v, x, yr);
            add(3, v, xr, yr);
            add(4, v, y, x);
            add(5, v, yr, x);
            add(6, v, y, xr);
            add(7, v, yr, xr);
        }
    auto best = CanonicalHash{};
    for (int s=0; s<8; ++s)
    {
        auto ws = s < 4 ? w : h;
        auto hs = s < 4 ? h : w;
        auto key = (uint64_t{ws} << 32) | (uint64_t{hs} << 16) | 0xffffU;
        views[s].hi += mix64(key ^ seed_hi);
        views[s].lo += mix64(key ^ seed_lo);
        if (s == 0 || views[s] < best.hash)
            best = {views[s], s};
    }
    return best;
}

struct FrameKey final
{
    Hash hash;
    State background{};

    auto operator==(const FrameKey&) const noexcept -> bool = default;
};

struct FrameKeyHash final
{
    auto operator()(const FrameKey& k) const noexcept -> size_t
    { return size_t(k.hash.lo ^ (k.hash.hi * 31) ^ k.background); }
};


// ---- Codes ---------------------------------------------------------------------

auto offset_digits(uint8_t state_count) -> int
{
    if (state_count <= 10)
        return 1;
    return state_count - 1 >= 100 ? 3 : 2;
}

auto check_island(const Island& island, uint8_t state_count, std::string_view what) -> void
{
    if (state_count < 2)
        throw std::invalid_argument(std::format("{}: state count {} is below 2", what,
                                                state_count));
    if (island.width == 0 || island.height == 0
        || island.offsets.size() != size_t{island.width} * island.height)
        throw std::invalid_argument(std::format(
            "{}: island box {}x{} does not match {} cells", what, island.width,
            island.height, island.offsets.size()));
    if (island.background >= state_count)
        throw std::invalid_argument(std::format(
            "{}: background {} is not below the state count {}", what,
            island.background, state_count));
    for (auto o : island.offsets)
        if (o >= state_count)
            throw std::invalid_argument(std::format(
                "{}: offset {} is not below the state count {}", what, o, state_count));
}

auto box_is_minimal(const Island& island) -> bool
{
    auto w = island.width;
    auto h = island.height;
    auto at = [&](uint32_t x, uint32_t y) { return island.offsets[size_t(y) * w + x]; };
    auto row = [&](uint32_t y) {
        for (uint32_t x=0; x<w; ++x)
            if (at(x, y) != 0)
                return true;
        return false;
    };
    auto col = [&](uint32_t x) {
        for (uint32_t y=0; y<h; ++y)
            if (at(x, y) != 0)
                return true;
        return false;
    };
    return row(0) && row(h - 1) && col(0) && col(w - 1);
}

auto parse_number(std::string_view text, std::string_view code) -> uint32_t
{
    auto value = uint32_t{};
    auto [end, ec] = std::from_chars(text.data(), text.data() + text.size(), value);
    if (text.empty() || ec != std::errc{} || end != text.data() + text.size())
        throw std::invalid_argument(std::format(
            "ca::init_islands: malformed island code '{}'", code));
    return value;
}


// ---- Enumeration ---------------------------------------------------------------

/// Boxes of the given area, `width >= height`, squarer first.
auto boxes_of_area(uint32_t area) -> std::vector<Box>
{
    auto result = std::vector<Box>{};
    for (uint32_t h=1; h*h<=area; ++h)
        if (area % h == 0)
            result.push_back({area / h, h});
    std::ranges::reverse(result);
    return result;
}

/// The canonical patterns of a box with `count` cells other than 0, in the
/// enumeration order (more symmetric first, then lexicographically), passed to
/// `emit` until it returns false; returns false if stopped.
template <typename Emit>
auto patterns_with_count(uint8_t state_count, Box box, uint32_t count, Emit&& emit) -> bool
{
    auto w = box.width;
    auto h = box.height;
    auto n = w * h;
    auto symmetry_count = w == h ? 8 : 4;

    struct Found final
    {
        int stabilizer;
        std::vector<State> cells;
    };
    auto found = std::vector<Found>{};

    // Positions: the combination `pos` of `count` cells out of n.
    auto pos = std::vector<uint32_t>(count);
    for (uint32_t i=0; i<count; ++i)
        pos[i] = i;
    auto cells = std::vector<State>(n);
    auto values = std::vector<State>(count);
    while (true)
    {
        auto top = false, bottom = false, left = false, right = false;
        for (auto p : pos)
        {
            auto x = p % w, y = p / w;
            top |= y == 0;
            bottom |= y == h - 1;
            left |= x == 0;
            right |= x == w - 1;
        }
        if (top && bottom && left && right)
        {
            std::ranges::fill(values, State{1});
            while (true)
            {
                std::ranges::fill(cells, State{0});
                for (uint32_t i=0; i<count; ++i)
                    cells[pos[i]] = values[i];
                auto canonical = true;
                auto stabilizer = 1;
                for (int s=1; s<symmetry_count && canonical; ++s)
                {
                    auto t = transform(w, h, cells.data(), s);
                    if (t.cells < cells)
                        canonical = false;
                    else if (t.cells == cells)
                        ++stabilizer;
                }
                if (canonical)
                    found.push_back({stabilizer, cells});

                // Next values (odometer over 1 .. N-1).
                auto i = count;
                while (i > 0 && values[i - 1] == state_count - 1)
                    values[--i] = 1;
                if (i == 0)
                    break;
                ++values[i - 1];
            }
        }

        // Next combination.
        auto i = count;
        while (i > 0 && pos[i - 1] == n - count + (i - 1))
            --i;
        if (i == 0)
            break;
        ++pos[i - 1];
        for (auto j=i; j<count; ++j)
            pos[j] = pos[j - 1] + 1;
    }

    std::ranges::sort(found, [](const Found& a, const Found& b) {
        return a.stabilizer != b.stabilizer ? a.stabilizer > b.stabilizer : a.cells < b.cells;
    });
    for (auto& f : found)
        if (!emit(f.cells))
            return false;
    return true;
}


// ---- Exact evolution on a plane ---------------------------------------------

/// The evolution of an island on a square array large enough for `steps` steps
/// never to reach its edge, so the result equals a run on any torus at least
/// as large: cells hold offsets from the background, only the box of cells
/// other than 0 and a margin of one cell are stepped.
class Plane final
{
public:
    Plane(const SumRule& rule, std::span<const State> uniform, const Island& island,
          uint32_t steps) :
        rule_{rule},
        uniform_{uniform},
        n_{rule.state_count},
        origin_{int32_t(steps + 2)},
        side_{std::max(island.width, island.height) + 2 * (steps + 2)},
        cur_(size_t{side_} * side_),
        nxt_(cur_.size()),
        background_{island.background}
    {
        for (uint32_t y=0; y<island.height; ++y)
            for (uint32_t x=0; x<island.width; ++x)
                cur_[index(origin_ + int32_t(x), origin_ + int32_t(y))] =
                    island.offsets[size_t(y) * island.width + x];
        written_cur_ = {origin_, origin_, origin_ + int32_t(island.width),
                        origin_ + int32_t(island.height)};
        box_ = shrink(written_cur_, cur_);
    }

    auto empty() const -> bool
    { return box_.x0 >= box_.x1; }

    auto step() -> void
    {
        if (empty())
        {
            background_ = uniform_[background_];
            return;
        }
        auto next_bg = uniform_[background_];
        auto absolute = std::array<State, 256>{};
        for (unsigned o=0; o<n_; ++o)
            absolute[o] = State((background_ + o) % n_);
        auto offset_of = std::array<State, 256>{};
        for (unsigned s=0; s<n_; ++s)
            offset_of[s] = State((s + n_ - next_bg) % n_);

        // Clear what the target held (two steps ago).
        for (auto y=written_nxt_.y0; y<written_nxt_.y1; ++y)
            std::fill_n(nxt_.begin() + index(written_nxt_.x0, y),
                        written_nxt_.x1 - written_nxt_.x0, State{0});

        auto r = Rect{box_.x0 - 1, box_.y0 - 1, box_.x1 + 1, box_.y1 + 1};
        auto out = Rect{r.x1, r.y1, r.x0, r.y0};
        const auto* map = rule_.map9.data();
        // Column sums of three rows, for x in [r.x0 - 1, r.x1 + 1).
        column_.resize(size_t(r.x1 - r.x0 + 2));
        auto* col = column_.data() - (r.x0 - 1);
        for (auto y=r.y0; y<r.y1; ++y)
        {
            const auto* p = cur_.data() + index(0, y - 1);
            const auto* c = cur_.data() + index(0, y);
            const auto* q = cur_.data() + index(0, y + 1);
            auto* d = nxt_.data() + index(0, y);
            for (auto x=r.x0-1; x<r.x1+1; ++x)
                col[x] = absolute[p[x]] + absolute[c[x]] + absolute[q[x]];
            for (auto x=r.x0; x<r.x1; ++x)
            {
                auto self = absolute[c[x]];
                int sum = col[x - 1] + col[x] + col[x + 1];
                if (!rule_.count_self)
                    sum -= self;
                auto o = offset_of[next_state(map, self, sum)];
                d[x] = o;
                if (o != 0)
                {
                    out.x0 = std::min(out.x0, x);
                    out.y0 = std::min(out.y0, y);
                    out.x1 = std::max(out.x1, x + 1);
                    out.y1 = std::max(out.y1, y + 1);
                }
            }
        }
        if (out.x0 >= out.x1)
            out = {};
        std::swap(cur_, nxt_);
        written_nxt_ = written_cur_;
        written_cur_ = r;
        box_ = out;
        background_ = next_bg;
    }

    auto frame() const -> Frame
    {
        auto f = Frame{.background = background_};
        if (empty())
            return f;
        f.x = box_.x0 - origin_;
        f.y = box_.y0 - origin_;
        f.width = uint32_t(box_.x1 - box_.x0);
        f.height = uint32_t(box_.y1 - box_.y0);
        f.offsets.reserve(size_t{f.width} * f.height);
        for (auto y=box_.y0; y<box_.y1; ++y)
            f.offsets.insert(f.offsets.end(), cur_.begin() + index(box_.x0, y),
                             cur_.begin() + index(box_.x1, y));
        return f;
    }

private:
    struct Rect final
    {
        int32_t x0{};
        int32_t y0{};
        int32_t x1{};
        int32_t y1{};
    };

    auto index(int32_t x, int32_t y) const -> size_t
    { return size_t(y) * side_ + size_t(x); }

    auto shrink(Rect r, const std::vector<State>& cells) const -> Rect
    {
        auto out = Rect{r.x1, r.y1, r.x0, r.y0};
        for (auto y=r.y0; y<r.y1; ++y)
            for (auto x=r.x0; x<r.x1; ++x)
                if (cells[index(x, y)] != 0)
                {
                    out.x0 = std::min(out.x0, x);
                    out.y0 = std::min(out.y0, y);
                    out.x1 = std::max(out.x1, x + 1);
                    out.y1 = std::max(out.y1, y + 1);
                }
        return out.x0 < out.x1 ? out : Rect{};
    }

    const SumRule& rule_;
    std::span<const State> uniform_;
    unsigned n_;
    int32_t origin_;
    uint32_t side_;
    std::vector<State> cur_;
    std::vector<State> nxt_;
    State background_;
    Rect box_;
    Rect written_cur_;   // where cells of cur_ may be other than 0
    Rect written_nxt_;   // the same for nxt_
    std::vector<int> column_;
};

auto check_rule(const SumRule& rule) -> void
{
    validate(rule, Topology::Torus);
    if (rule.state_count < 2)
        throw std::invalid_argument("ca::init_islands: a rule of fewer than 2 states");
}

/// The box centre of a frame, in half cells.
auto centre2(const Frame& f) -> std::pair<int, int>
{ return {2 * f.x + int(f.width), 2 * f.y + int(f.height)}; }

/// The offset of a frame's cell at absolute position (x, y), 0 outside its box.
auto offset_at(const Frame& f, int32_t x, int32_t y) -> State
{
    if (x < f.x || y < f.y || x >= f.x + int32_t(f.width) || y >= f.y + int32_t(f.height))
        return 0;
    return f.offsets[size_t(y - f.y) * f.width + size_t(x - f.x)];
}


// ---- Spaceships with debris (vibe 000014, A4) -------------------------------------

/// A frame as an island (its box is minimal: the frames of a Plane are).
auto frame_island(const Frame& f) -> Island
{ return {f.background, f.width, f.height, f.offsets}; }

/// The ship of a cycle of frames: the phase with the smallest box area, then the
/// fewest cells, then the smallest canonical island (background, then offsets), so
/// the choice depends on the ship alone, not on where its cycle was first seen.
auto ship_island(std::span<const Frame> cycle) -> Island
{
    struct Key final
    {
        uint64_t area;
        size_t cells;
        Island island;
    };
    auto less = [](const Key& a, const Key& b) {
        if (a.area != b.area)
            return a.area < b.area;
        if (a.cells != b.cells)
            return a.cells < b.cells;
        const auto& x = a.island;
        const auto& y = b.island;
        return std::tie(x.background, x.width, x.height, x.offsets)
             < std::tie(y.background, y.width, y.height, y.offsets);
    };
    auto best = std::optional<Key>{};
    for (const auto& f : cycle)
    {
        if (f.offsets.empty())
            continue;
        auto key = Key{uint64_t{f.width} * f.height,
                       size_t(std::ranges::count_if(f.offsets, [](State o) { return o != 0; })),
                       canonical(frame_island(f))};
        if (!best || less(key, *best))
            best = std::move(key);
    }
    if (!best)
        throw std::logic_error("ca::init_islands: a ship cycle without cells");
    return std::move(best->island);
}

/// The groups of a frame's cells other than 0 linked at Chebyshev distance 2 or
/// less, each as the positions of its cells in the frame's box, in the order of
/// their first cell row by row.
auto cell_groups(const Frame& f) -> std::vector<std::vector<std::pair<int32_t, int32_t>>>
{
    auto w = int32_t(f.width), h = int32_t(f.height);
    auto label = std::vector<int32_t>(f.offsets.size(), -1);
    auto groups = std::vector<std::vector<std::pair<int32_t, int32_t>>>{};
    auto stack = std::vector<std::pair<int32_t, int32_t>>{};
    for (int32_t y=0; y<h; ++y)
        for (int32_t x=0; x<w; ++x)
        {
            auto i = size_t(y) * w + x;
            if (f.offsets[i] == 0 || label[i] >= 0)
                continue;
            auto g = int32_t(groups.size());
            groups.emplace_back();
            label[i] = g;
            stack.push_back({x, y});
            while (!stack.empty())
            {
                auto [cx, cy] = stack.back();
                stack.pop_back();
                groups.back().push_back({cx, cy});
                for (auto ny=std::max(0, cy - 2); ny<=std::min(h - 1, cy + 2); ++ny)
                    for (auto nx=std::max(0, cx - 2); nx<=std::min(w - 1, cx + 2); ++nx)
                    {
                        auto j = size_t(ny) * w + nx;
                        if (f.offsets[j] != 0 && label[j] < 0)
                        {
                            label[j] = g;
                            stack.push_back({nx, ny});
                        }
                    }
            }
        }
    return groups;
}

/// A frame seen shifted by (dx, dy).
struct View final
{
    const Frame* frame{};
    int32_t dx{};
    int32_t dy{};
};

/// Whether two frames (positions in the same coordinates, after their shifts) have
/// cells within Chebyshev distance 2 of each other.
auto near(View va, View vb) -> bool
{
    if (va.frame->offsets.empty() || vb.frame->offsets.empty())
        return false;
    auto a = Frame{.x = va.frame->x + va.dx, .y = va.frame->y + va.dy,
                   .width = va.frame->width, .height = va.frame->height};
    auto b = Frame{.x = vb.frame->x + vb.dx, .y = vb.frame->y + vb.dy,
                   .width = vb.frame->width, .height = vb.frame->height};
    if (a.x > b.x + int32_t(b.width) + 1 || b.x > a.x + int32_t(a.width) + 1
        || a.y > b.y + int32_t(b.height) + 1 || b.y > a.y + int32_t(a.height) + 1)
        return false;
    auto small = va.frame->offsets.size() <= vb.frame->offsets.size();
    const auto& s = small ? a : b;
    const auto& so = small ? va.frame->offsets : vb.frame->offsets;
    const auto& o = small ? b : a;
    const auto& oo = small ? vb.frame->offsets : va.frame->offsets;
    auto other_at = [&](int32_t x, int32_t y) -> bool {
        if (x < o.x || y < o.y || x >= o.x + int32_t(o.width) || y >= o.y + int32_t(o.height))
            return false;
        return oo[size_t(y - o.y) * o.width + size_t(x - o.x)] != 0;
    };
    for (uint32_t y=0; y<s.height; ++y)
        for (uint32_t x=0; x<s.width; ++x)
        {
            if (so[size_t(y) * s.width + x] == 0)
                continue;
            auto ax = s.x + int32_t(x), ay = s.y + int32_t(y);
            for (auto dy=-2; dy<=2; ++dy)
                for (auto dx=-2; dx<=2; ++dx)
                    if (other_at(ax + dx, ay + dy))
                        return true;
        }
    return false;
}

/// A hash of a frame's background and pattern, free of its position.
auto pattern_hash(const Frame& f) -> uint64_t
{
    auto h = mix64((uint64_t{f.background} << 48) | (uint64_t{f.width} << 24) | f.height);
    auto n = f.offsets.size();
    auto i = size_t{0};
    for (; i+8<=n; i+=8)
    {
        auto word = uint64_t{};
        std::memcpy(&word, f.offsets.data() + i, 8);
        h = mix64(h ^ word);
    }
    for (; i<n; ++i)
        h = mix64(h ^ f.offsets[i]);
    return h;
}

/// One part of a split running alone: its frames in the coordinates of the
/// frame that was split, and its repeat once found (translation only, so the
/// period is the true one).
class PartRun final
{
public:
    PartRun(const SumRule& rule, std::span<const State> uniform, const Island& island,
            int32_t x, int32_t y, uint32_t steps) :
        plane_{rule, uniform, island, steps}, x_{x}, y_{y}
    { record(0); }

    /// Step t: once repeated, the part is not stepped: its frames follow from the
    /// cycle.
    auto step(uint32_t t) -> void
    {
        if (repeated_)
            return;
        plane_.step();
        record(t);
    }

    auto repeated() const -> bool
    { return repeated_; }

    /// The cells other than 0 of the last frame.
    auto cells() const -> size_t
    { return cells_; }

    auto vanished() const -> bool
    { return vanished_; }

    auto ship() const -> bool
    { return repeated_ && !vanished_ && (dx_ != 0 || dy_ != 0); }

    /// The frame at step t (from the cycle after the repeat).
    auto view(uint64_t t) const -> View
    {
        if (t < frames_.size())
            return {&frames_[t], 0, 0};
        auto k = int32_t((t - t1_) / period_);
        return {&frames_[t1_ + (t - t1_) % period_], k * dx_, k * dy_};
    }

    auto first() const -> const Frame&
    { return frames_.front(); }

    auto period() const -> uint32_t
    { return period_; }

    auto dx() const -> int32_t
    { return dx_; }

    auto dy() const -> int32_t
    { return dy_; }

    auto cycle() const -> std::span<const Frame>
    { return std::span{frames_}.subspan(t1_, period_); }

    /// The box [x0, x1) x [y0, y1) at step s (at or after the repeat began).
    auto box_at(uint64_t s) const -> std::array<int64_t, 4>
    {
        auto k = int64_t((s - t1_) / period_);
        const auto& f = frames_[t1_ + (s - t1_) % period_];
        auto x0 = int64_t{f.x} + k * dx_, y0 = int64_t{f.y} + k * dy_;
        return {x0, y0, x0 + f.width, y0 + f.height};
    }

private:
    auto record(uint32_t t) -> void
    {
        auto f = plane_.frame();
        f.x += x_;
        f.y += y_;
        cells_ = size_t(std::ranges::count_if(f.offsets, [](State o) { return o != 0; }));
        if (!repeated_)
        {
            if (plane_.empty())
            {
                repeated_ = vanished_ = true;
                t1_ = t;
                period_ = 1;
            }
            else
            {
                auto h = pattern_hash(f);
                auto [lo, hi] = seen_.equal_range(h);
                for (auto it=lo; it!=hi; ++it)
                {
                    const auto& e = frames_[it->second];
                    if (e.background == f.background && e.width == f.width
                        && e.height == f.height && e.offsets == f.offsets)
                    {
                        repeated_ = true;
                        t1_ = it->second;
                        period_ = t - t1_;
                        dx_ = f.x - e.x;
                        dy_ = f.y - e.y;
                        break;
                    }
                }
                seen_.emplace(h, t);
            }
        }
        frames_.push_back(std::move(f));
    }

    Plane plane_;
    int32_t x_;
    int32_t y_;
    std::vector<Frame> frames_;
    std::unordered_multimap<uint64_t, uint32_t> seen_;
    size_t cells_{};
    bool repeated_{};
    bool vanished_{};
    uint32_t t1_{};
    uint32_t period_{};
    int32_t dx_{};
    int32_t dy_{};
};

/// Whether two repeating parts stay apart forever from step s on: along an axis,
/// in one order, a gap of at least 3 cells at every step of a common period, and
/// a relative shift over it that does not shrink the gap.
auto apart_forever(const PartRun& a, const PartRun& b, uint64_t s, uint64_t limit) -> bool
{
    auto l = std::lcm(uint64_t{a.period()}, uint64_t{b.period()});
    if (l > limit)
        return false;
    auto ka = int64_t(l / a.period()), kb = int64_t(l / b.period());
    auto drift_x = kb * b.dx() - ka * a.dx();    // of b relative to a
    auto drift_y = kb * b.dy() - ka * a.dy();
    // ok[0]: b right of a, [1]: b left of a, [2]: b below a, [3]: b above a.
    auto ok = std::array{drift_x >= 0, drift_x <= 0, drift_y >= 0, drift_y <= 0};
    for (auto t=s; t<s+l && std::ranges::any_of(ok, std::identity{}); ++t)
    {
        auto [ax0, ay0, ax1, ay1] = a.box_at(t);
        auto [bx0, by0, bx1, by1] = b.box_at(t);
        // Cells at least 3 apart: the first cell of one is at least 3 past the
        // last cell (x1 - 1) of the other.
        ok[0] = ok[0] && bx0 - ax1 >= 2;
        ok[1] = ok[1] && ax0 - bx1 >= 2;
        ok[2] = ok[2] && by0 - ay1 >= 2;
        ok[3] = ok[3] && ay0 - by1 >= 2;
    }
    return std::ranges::any_of(ok, std::identity{});
}

auto split_frame(const SumRule& rule, std::span<const State> uniform, const Frame& frame,
                 uint32_t part_steps) -> std::optional<Debris>
{
    auto frame_cells = size_t(std::ranges::count_if(frame.offsets, [](State o) { return o != 0; }));
    if (frame_cells > split_cell_limit)
        return {};
    auto groups = cell_groups(frame);
    if (groups.size() < 2)
        return {};

    // A part: its groups (ascending) and its run alone from the frame.
    struct Part final
    {
        std::vector<size_t> groups;
        std::unique_ptr<PartRun> run;
    };
    auto start = [&](const std::vector<size_t>& members) {
        auto x0 = std::numeric_limits<int32_t>::max(), y0 = x0;
        auto x1 = std::numeric_limits<int32_t>::min(), y1 = x1;
        for (auto g : members)
            for (auto [x, y] : groups[g])
            {
                x0 = std::min(x0, x);
                y0 = std::min(y0, y);
                x1 = std::max(x1, x + 1);
                y1 = std::max(y1, y + 1);
            }
        auto island = Island{frame.background, uint32_t(x1 - x0), uint32_t(y1 - y0), {}};
        island.offsets.assign(size_t{island.width} * island.height, 0);
        for (auto g : members)
            for (auto [x, y] : groups[g])
                island.offsets[size_t(y - y0) * island.width + size_t(x - x0)] =
                    frame.offsets[size_t(y) * frame.width + size_t(x)];
        return std::make_unique<PartRun>(rule, uniform, island, frame.x + x0, frame.y + y0,
                                         part_steps);
    };
    auto parts = std::vector<Part>{};
    for (size_t g=0; g<groups.size(); ++g)
        parts.push_back({{g}, start({g})});

    // Merges parts i and j at step s: the merged part runs again from the frame up
    // to s; if it comes near another part on the way, that one joins and the run
    // starts again. The other parts' runs stay valid: they do not depend on it.
    auto merge = [&](size_t i, size_t j, uint32_t s) {
        auto members = parts[i].groups;
        members.insert(members.end(), parts[j].groups.begin(), parts[j].groups.end());
        auto others = std::vector<Part>{};
        for (size_t k=0; k<parts.size(); ++k)
            if (k != i && k != j)
                others.push_back(std::move(parts[k]));
        auto run = std::unique_ptr<PartRun>{};
        for (auto again=true; again; )
        {
            again = false;
            std::ranges::sort(members);
            run = start(members);
            for (uint32_t t=1; t<=s && !again; ++t)
            {
                run->step(t);
                for (size_t k=0; k<others.size(); ++k)
                    if (near(run->view(t), others[k].run->view(t)))
                    {
                        members.insert(members.end(), others[k].groups.begin(),
                                       others[k].groups.end());
                        others.erase(others.begin() + ptrdiff_t(k));
                        again = true;
                        break;
                    }
            }
        }
        others.push_back({std::move(members), std::move(run)});
        std::ranges::sort(others, {}, [](const Part& p) { return p.groups.front(); });
        parts = std::move(others);
    };

    // A part growing past this many cells gives up (a puffer's engine alone
    // rebuilds its trail; stepping and hashing it to part_steps would be most of the
    // cost): only ships with a long growing transient are lost.
    auto cell_limit = 2 * frame_cells + 64;
    auto s = uint32_t{0};
    while (!std::ranges::all_of(parts, [](const Part& p) { return p.run->repeated(); }))
    {
        if (++s > part_steps)
            return {};
        for (auto& p : parts)
        {
            p.run->step(s);
            if (p.run->cells() > cell_limit)
                return {};
        }
        for (auto merged=true; merged && parts.size() >= 2; )
        {
            merged = false;
            for (size_t i=0; i<parts.size() && !merged; ++i)
                for (size_t j=i+1; j<parts.size() && !merged; ++j)
                    if (near(parts[i].run->view(s), parts[j].run->view(s)))
                    {
                        merge(i, j, s);
                        merged = true;
                    }
        }
        if (parts.size() < 2)
            return {};
    }

    auto result = Debris{.parts = uint32_t(parts.size())};
    for (size_t i=0; i<parts.size(); ++i)
    {
        const auto& a = *parts[i].run;
        if (a.vanished())
            continue;
        for (size_t j=i+1; j<parts.size(); ++j)
            if (!parts[j].run->vanished()
                && !apart_forever(a, *parts[j].run, s, uint64_t{4} * part_steps))
                return {};
    }
    for (const auto& p : parts)
    {
        const auto& r = *p.run;
        if (r.ship())
            result.ships.push_back({r.period(), r.dx(), r.dy(), ship_island(r.cycle())});
        else
            result.debris_cells += uint32_t(std::ranges::count_if(
                r.first().offsets, [](State o) { return o != 0; }));
    }
    if (result.ships.empty())
        return {};
    return result;
}

} // anonymous namespace


auto island_code(const Island& island, uint8_t state_count) -> std::string
{
    check_island(island, state_count, "ca::init_islands::island_code");
    auto digits = offset_digits(state_count);
    auto code = std::format("B{}:{}x{}:", island.background, island.width, island.height);
    for (uint32_t y=0; y<island.height; ++y)
    {
        if (y > 0)
            code += '/';
        for (uint32_t x=0; x<island.width; ++x)
            code += std::format("{:0{}}", island.offsets[size_t(y) * island.width + x],
                                digits);
    }
    return code;
}

auto parse_island_code(std::string_view code, uint8_t state_count) -> Island
{
    auto malformed = [&] {
        return std::invalid_argument(std::format(
            "ca::init_islands: malformed island code '{}'", code));
    };
    if (code.size() < 2 || code[0] != 'B')
        throw malformed();
    auto c1 = code.find(':');
    auto c2 = code.find(':', c1 == code.npos ? c1 : c1 + 1);
    if (c1 == code.npos || c2 == code.npos)
        throw malformed();
    auto box = code.substr(c1 + 1, c2 - c1 - 1);
    auto xpos = box.find('x');
    if (xpos == box.npos)
        throw malformed();
    auto island = Island{};
    auto background = parse_number(code.substr(1, c1 - 1), code);
    island.width = parse_number(box.substr(0, xpos), code);
    island.height = parse_number(box.substr(xpos + 1), code);
    if (background > 255 || island.width == 0 || island.height == 0
        || island.width > 4096 || island.height > 4096)
        throw malformed();
    island.background = State(background);

    auto rows = code.substr(c2 + 1);
    auto digits = size_t{};
    for (uint32_t y=0; y<island.height; ++y)
    {
        auto slash = rows.find('/');
        if ((slash == rows.npos) != (y + 1 == island.height))
            throw malformed();
        auto row = rows.substr(0, slash);
        rows = slash == rows.npos ? std::string_view{} : rows.substr(slash + 1);
        if (row.size() % island.width != 0 || row.empty())
            throw malformed();
        if (y == 0)
            digits = row.size() / island.width;
        if (row.size() != digits * island.width)
            throw malformed();
        for (uint32_t x=0; x<island.width; ++x)
        {
            auto v = parse_number(row.substr(x * digits, digits), code);
            if (v > 255)
                throw malformed();
            island.offsets.push_back(State(v));
        }
    }
    if (digits != size_t(offset_digits(state_count)))
        throw std::invalid_argument(std::format(
            "ca::init_islands: island code '{}' should have {} digit(s) per offset at {} "
            "states", code, offset_digits(state_count), state_count));
    check_island(island, state_count, "ca::init_islands::parse_island_code");
    if (!box_is_minimal(island))
        throw std::invalid_argument(std::format(
            "ca::init_islands: the box of island code '{}' is not minimal", code));
    return island;
}

auto place(const Island& island, uint8_t state_count, Size size) -> std::vector<State>
{
    check_island(island, state_count, "ca::init_islands::place");
    if (island.width > size.width || island.height > size.height)
        throw std::invalid_argument(std::format(
            "ca::init_islands::place: island box {}x{} does not fit the field {}x{}",
            island.width, island.height, size.width, size.height));
    auto field = std::vector<State>(size.cell_count(), island.background);
    auto x0 = (size.width - island.width) / 2;
    auto y0 = (size.height - island.height) / 2;
    for (uint32_t y=0; y<island.height; ++y)
        for (uint32_t x=0; x<island.width; ++x)
            field[size_t(y0 + y) * size.width + x0 + x] = State(
                (island.background + island.offsets[size_t(y) * island.width + x])
                % state_count);
    return field;
}


auto canonical(const Island& island) -> Island
{
    auto best = std::optional<Pattern>{};
    for (int s=0; s<8; ++s)
    {
        auto t = transform(island.width, island.height, island.offsets.data(), s);
        if (t.width < t.height)
            continue;
        if (!best || t.cells < best->cells)
            best = std::move(t);
    }
    return {island.background, best->width, best->height, std::move(best->cells)};
}


auto box_after(Box box) -> Box
{
    auto area = box.width * box.height;
    auto boxes = boxes_of_area(area);
    auto it = std::ranges::find(boxes, box);
    if (it == boxes.end())
        throw std::invalid_argument(std::format(
            "ca::init_islands::box_after: {}x{} is not a box with width >= height",
            box.width, box.height));
    if (++it != boxes.end())
        return *it;
    return boxes_of_area(area + 1).front();
}

auto enumerate(uint8_t state_count, uint64_t budget, std::optional<Box> last_box)
    -> Enumeration
{
    if (state_count < 2)
        throw std::invalid_argument(std::format(
            "ca::init_islands::enumerate: state count {} is below 2", state_count));
    if (last_box)
    {
        if (last_box->height > last_box->width)
            std::swap(last_box->width, last_box->height);
        if (last_box->height == 0)
            throw std::invalid_argument("ca::init_islands::enumerate: empty last box");
    }

    auto result = Enumeration{};
    if (budget == 0)
        return result;
    for (auto box = Box{1, 1};; box = box_after(box))
    {
        if (last_box && box.width * box.height > last_box->width * last_box->height)
            return result;
        auto full = true;
        for (uint32_t count=1; count<=box.width*box.height && full; ++count)
            full = patterns_with_count(
                state_count, box, count, [&](const std::vector<State>& cells) {
                    for (unsigned b=0; b<state_count; ++b)
                    {
                        if (result.islands.size() == budget)
                            return false;
                        result.islands.push_back(
                            {State(b), box.width, box.height, cells});
                    }
                    return true;
                });
        if (!full)
            return result;
        result.last_complete_box = box;
        if (result.islands.size() == budget || (last_box && box == *last_box))
            return result;
    }
}


auto outcome_name(Outcome outcome) -> std::string_view
{
    switch (outcome)
    {
    case Outcome::Vanished: return "vanished";
    case Outcome::Periodic: return "periodic";
    case Outcome::Spaceship: return "spaceship";
    case Outcome::SpaceshipDebris: return "spaceship_debris";
    case Outcome::BoundedAperiodic: return "bounded_aperiodic";
    case Outcome::GrowsLine: return "grows_line";
    case Outcome::GrowsStillInterior: return "grows_still_interior";
    case Outcome::GrowsActiveInterior: return "grows_active_interior";
    case Outcome::Merged: return "merged";
    }
    return "unknown";
}

namespace {

/// Spaceships with debris: splits the frame at T, else (if `debris_steps` is
/// above T) the frame at `debris_steps`; on a result, the outcome becomes
/// SpaceshipDebris. Frames after T are not recorded for merging.
auto split_result(const SumRule& rule, std::span<const State> uniform, const Island& island,
                  const Frame& last, const PreRunOptions& options, PreRunResult& result)
    -> void
{
    auto frame = last;
    auto step = options.steps;
    auto debris = split_frame(rule, uniform, frame, options.part_steps);
    if (!debris && options.debris_steps > options.steps)
    {
        auto plane = Plane{rule, uniform, island, options.debris_steps};
        for (uint32_t t=0; t<options.debris_steps; ++t)
            plane.step();
        if (plane.empty())
            return;
        frame = plane.frame();
        step = options.debris_steps;
        debris = split_frame(rule, uniform, frame, options.part_steps);
    }
    if (!debris)
        return;
    result.outcome = Outcome::SpaceshipDebris;
    result.ships = uint32_t(debris->ships.size());
    result.debris_cells = debris->debris_cells;
    const Ship* fastest = nullptr;
    for (const auto& ship : debris->ships)
    {
        // max(|dx|, |dy|) / period, compared without division.
        auto speed = [](const Ship& s) {
            return uint64_t(std::max(std::abs(s.dx), std::abs(s.dy)));
        };
        if (!fastest || speed(ship) * fastest->period > speed(*fastest) * ship.period)
            fastest = &ship;
        if (std::ranges::find(result.ship_islands, ship.island) == result.ship_islands.end())
            result.ship_islands.push_back(ship.island);
    }
    result.period = fastest->period;
    result.dx = fastest->dx;
    result.dy = fastest->dy;
    result.found_step = step;
    result.width = frame.width;
    result.height = frame.height;
    result.cells = uint32_t(std::ranges::count_if(frame.offsets, [](State o) { return o != 0; }));
}

} // anonymous namespace


auto pre_run(const SumRule& rule, std::span<const Island> islands,
             const PreRunOptions& options) -> std::vector<PreRunResult>
{
    check_rule(rule);
    if (options.transient >= options.steps)
        throw std::invalid_argument(std::format(
            "ca::init_islands::pre_run: the transient {} is not below the steps {}",
            options.transient, options.steps));
    for (const auto& island : islands)
        check_island(island, rule.state_count, "ca::init_islands::pre_run");

    auto uniform = analysis::uniform_map(rule);
    auto T = options.steps;
    auto results = std::vector<PreRunResult>(islands.size());

    auto largest = uint32_t{1};
    for (const auto& island : islands)
        largest = std::max({largest, island.width, island.height});
    auto keys = Keys{rule.state_count, largest + 2 * (T + 2)};

    // The small frames of the islands before: key -> (island, step).
    auto seen = std::unordered_map<FrameKey, std::pair<int64_t, uint32_t>, FrameKeyHash>{};

    for (size_t i=0; i<islands.size(); ++i)
    {
        auto& result = results[i];
        auto plane = Plane{rule, uniform, islands[i], T};
        auto frames = std::vector<Frame>{};
        // Canonical hashes of the frames, computed when needed.
        auto hashes = std::vector<std::optional<CanonicalHash>>{};
        auto hash_of = [&](uint32_t t) -> const CanonicalHash& {
            if (!hashes[t])
            {
                const auto& f = frames[t];
                hashes[t] = canonical_hash(keys, f.width, f.height, f.offsets.data());
            }
            return *hashes[t];
        };
        // Frames of this island by their invariant.
        auto own = std::unordered_multimap<uint64_t, uint32_t>{};
        auto counts = std::vector<uint32_t>(rule.state_count);
        auto done = false;

        // Growth outcomes from the frames t0..te (the island ran te steps without
        // vanishing, repeating or merging).
        auto classify_growth = [&](uint32_t te, PreRunResult& r) {
            const auto& f0 = frames[options.transient];
            const auto& fT = frames[te];
            auto dw = int64_t{fT.width} - f0.width;
            auto dh = int64_t{fT.height} - f0.height;
            r.growth_speed =
                std::max<double>(0, double(std::max(dw, dh)) / (2.0 * (te - options.transient)));
            auto grows_w = dw >= int64_t{options.growth};
            auto grows_h = dh >= int64_t{options.growth};
            if (!grows_w && !grows_h)
                r.outcome = Outcome::BoundedAperiodic;
            else if (grows_w != grows_h)
                r.outcome = Outcome::GrowsLine;
            else
            {
                r.outcome = Outcome::GrowsActiveInterior;
                // The latest earlier frame on the same background.
                auto t1 = int64_t{te} - 1;
                while (t1 >= 0 && frames[size_t(t1)].background != fT.background)
                    --t1;
                auto d = int32_t(options.interior_depth);
                auto x0 = fT.x + d, x1 = fT.x + int32_t(fT.width) - d;
                auto y0 = fT.y + d, y1 = fT.y + int32_t(fT.height) - d;
                if (t1 >= 0 && x0 < x1 && y0 < y1)
                {
                    const auto& f1 = frames[size_t(t1)];
                    auto changed = size_t{};
                    auto states = std::array<bool, 256>{};
                    for (auto y=y0; y<y1; ++y)
                        for (auto x=x0; x<x1; ++x)
                        {
                            auto o = offset_at(fT, x, y);
                            changed += o != offset_at(f1, x, y);
                            states[(fT.background + o) % rule.state_count] = true;
                        }
                    r.interior_change =
                        double(changed) / (double(x1 - x0) * double(y1 - y0));
                    if (r.interior_change <= options.still_share
                        && std::ranges::count(states, true) >= 2)
                        r.outcome = Outcome::GrowsStillInterior;
                }
            }
        };

        for (uint32_t t=0; !done; ++t)
        {
            if (t > 0)
                plane.step();
            frames.push_back(plane.frame());
            hashes.emplace_back();
            const auto& f = frames.back();
            std::ranges::fill(counts, 0u);
            for (auto o : f.offsets)
                ++counts[o];
            result.steps_run = t;
            result.found_step = t;
            result.width = f.width;
            result.height = f.height;
            result.cells = uint32_t(f.offsets.size() - counts[0]);

            if (plane.empty())
            {
                result.outcome = Outcome::Vanished;
                break;
            }

            // The invariant: unchanged by shifts and symmetries.
            auto invariant = mix64((uint64_t{f.background} << 48)
                                   | (uint64_t{std::min(f.width, f.height)} << 24)
                                   | std::max(f.width, f.height));
            for (unsigned v=1; v<rule.state_count; ++v)
                invariant = mix64(invariant ^ counts[v]);

            // A repeat of an earlier frame of this island, up to a symmetry.
            auto repeated = false;
            auto [lo, hi] = own.equal_range(invariant);
            for (auto it=lo; it!=hi && !repeated; ++it)
            {
                auto t1 = it->second;
                const auto& f1 = frames[t1];
                if (f1.background != f.background || hash_of(t1).hash != hash_of(t).hash)
                    continue;
                auto sigma = symmetry_index(multiply(
                    inverse(symmetries[hash_of(t).symmetry]), symmetries[hash_of(t1).symmetry]));
                auto image = transform(f1.width, f1.height, f1.offsets.data(), sigma);
                if (image != Pattern{f.width, f.height, f.offsets})
                    continue;
                auto [cx1, cy1] = centre2(f1);
                auto [cx, cy] = centre2(f);
                // The shift over m repeats: the sum of sigma^k d, k < m, with m
                // the order of sigma.
                auto d = std::pair{cx - cx1, cy - cy1};
                auto total = std::pair{0, 0};
                auto power = symmetries[0];
                auto m = 0u;
                do
                {
                    auto [ax, ay] = apply(power, d.first, d.second);
                    total.first += ax;
                    total.second += ay;
                    power = multiply(symmetries[sigma], power);
                    ++m;
                }
                while (power != symmetries[0]);
                result.period = m * (t - t1);
                result.dx = total.first / 2;
                result.dy = total.second / 2;
                result.outcome = total == std::pair{0, 0}
                    ? Outcome::Periodic : Outcome::Spaceship;
                if (result.outcome == Outcome::Spaceship)
                {
                    // The frames t1 .. t-1 show every phase up to a symmetry.
                    result.ships = 1;
                    result.ship_islands = {ship_island(std::span{frames}.subspan(t1, t - t1))};
                }
                repeated = true;
            }
            if (repeated)
                break;

            // A small frame an earlier island went through.
            if (f.offsets.size() <= options.merge_cells)
            {
                auto key = FrameKey{hash_of(t).hash, f.background};
                if (auto it = seen.find(key); it != seen.end())
                {
                    result.outcome = Outcome::Merged;
                    result.merged_into = it->second.first;
                    const auto& into = results[size_t(result.merged_into)];
                    result.merged_root = into.outcome == Outcome::Merged
                        ? into.merged_root : result.merged_into;
                    break;
                }
            }
            own.emplace(invariant, t);

            if (t == options.early_step && t > options.transient && t < T)
            {
                auto early = result;
                classify_growth(t, early);
                if (early.outcome == Outcome::GrowsActiveInterior
                    && early.growth_speed >= options.early_speed
                    && early.interior_change > options.early_share)  // false for NaN
                {
                    result = early;
                    break;
                }
            }

            if (t == T)
                done = true;
        }

        if (done)
        {
            classify_growth(T, result);
            if (options.debris_steps > 0
                && (result.outcome == Outcome::BoundedAperiodic
                    || result.outcome == Outcome::GrowsLine))
                split_result(rule, uniform, islands[i], frames.back(), options, result);
        }

        for (uint32_t t=0; t<frames.size(); ++t)
            if (hashes[t] && frames[t].offsets.size() <= options.merge_cells)
                seen.try_emplace(FrameKey{hashes[t]->hash, frames[t].background},
                                 int64_t(i), t);
    }
    return results;
}


auto evolve(const SumRule& rule, const Island& island, uint32_t steps) -> Frame
{
    check_rule(rule);
    check_island(island, rule.state_count, "ca::init_islands::evolve");
    auto uniform = analysis::uniform_map(rule);
    auto plane = Plane{rule, uniform, island, steps};
    for (uint32_t t=0; t<steps; ++t)
        plane.step();
    return plane.frame();
}


auto kept(const Profile& profile, const PreRunResult& result) -> bool
{
    switch (profile.kind)
    {
    case Profile::Kind::Movers:
        switch (result.outcome)
        {
        case Outcome::Spaceship:
        case Outcome::SpaceshipDebris:
        case Outcome::BoundedAperiodic:
        case Outcome::GrowsLine:
            return true;
        case Outcome::GrowsActiveInterior:
            return result.growth_speed < profile.max_speed;
        default:
            return false;
        }
    case Profile::Kind::Fillers:
        return result.outcome == Outcome::GrowsStillInterior
            || (profile.keep_spaceships && (result.outcome == Outcome::Spaceship
                                            || result.outcome == Outcome::SpaceshipDebris));
    }
    return false;
}

auto split_debris(const SumRule& rule, const Frame& frame, uint32_t part_steps)
    -> std::optional<Debris>
{
    check_rule(rule);
    auto uniform = analysis::uniform_map(rule);
    return split_frame(rule, uniform, frame, part_steps);
}

} // namespace ca::init_islands
