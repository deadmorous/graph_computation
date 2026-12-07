/** @file
 * @brief Configuration of a scan: which runs to make and what to measure.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca_gold_pan/scan_config.hpp"

#include "ca/metrics/metric.hpp"
#include "ca/rule_code.hpp"

#include "gc_app/nodes/cell_aut/rule_reader.hpp"
#include "gc_app/types/cell2d_rules.hpp"

#include <yaml-cpp/yaml.h>

#include <algorithm>
#include <format>
#include <fstream>
#include <sstream>
#include <stdexcept>


namespace ca_gold_pan {

namespace fs = std::filesystem;

namespace {

struct ConfigError final : std::runtime_error
{
    using std::runtime_error::runtime_error;
};

[[noreturn]] auto fail(const YAML::Node& node, std::string_view message) -> void
{
    auto mark = node.Mark();
    if (mark.is_null())
        throw ConfigError(std::format("Scan config: {}", message));
    throw ConfigError(std::format(
        "Scan config, line {}: {}", mark.line + 1, message));
}

template <typename T>
auto as(const YAML::Node& node, std::string_view what) -> T
{
    try {
        return node.as<T>();
    }
    catch (const YAML::Exception&) {
        fail(node, std::format("invalid {}", what));
    }
}

auto load_rule_file(const fs::path& path, const fs::path& base_dir) -> ScanRule
{
    auto rules = gc_app::cell_aut::read_rules(path.string());
    rules.tor = true;
    return {
        .rule = gc_app::to_ca_rule(rules),
        .origin = path.lexically_relative(base_dir).generic_string()
    };
}

auto parse_rules(const YAML::Node& node, const fs::path& base_dir)
    -> std::vector<ScanRule>
{
    if (!node.IsSequence())
        fail(node, "'rules' must be a list");

    auto result = std::vector<ScanRule>{};
    for (const auto& item : node)
    {
        try {
            if (item.IsScalar())
            {
                result.push_back({
                    .rule = ca::parse_rule_code(item.as<std::string>()),
                    .origin = "inline"
                });
            }
            else if (item["file"])
            {
                result.push_back(load_rule_file(
                    base_dir / as<std::string>(item["file"], "file"), base_dir));
            }
            else if (item["dir"])
            {
                auto dir = base_dir / as<std::string>(item["dir"], "dir");
                auto files = std::vector<fs::path>{};
                for (const auto& entry : fs::recursive_directory_iterator(dir))
                    if (entry.is_regular_file() && entry.path().extension() == ".rul")
                        files.push_back(entry.path());
                if (files.empty())
                    fail(item, std::format("no .rul files in '{}'", dir.string()));
                std::ranges::sort(files);
                for (const auto& file : files)
                    result.push_back(load_rule_file(file, base_dir));
            }
            else
                fail(item, "a rule must be a rule code, {file: ...} or {dir: ...}");
        }
        catch (const ConfigError&) {
            throw;
        }
        catch (const std::exception& e) {
            fail(item, e.what());
        }
    }
    return result;
}

auto parse_region(const YAML::Node& node) -> ca::InitRegion
{
    auto s = as<std::string>(node, "region");
    if (s == "whole")
        return ca::InitRegion::Whole;
    if (s == "disk")
        return ca::InitRegion::Disk;
    if (s == "square")
        return ca::InitRegion::Square;
    fail(node, std::format("unknown region '{}'", s));
}

auto parse_inits(const YAML::Node& node) -> std::vector<ScanInit>
{
    if (!node.IsSequence())
        fail(node, "'initial_conditions' must be a list");

    auto result = std::vector<ScanInit>{};
    for (const auto& item : node)
    {
        auto init = ScanInit{};
        if (!item["name"])
            fail(item, "initial condition without a name");
        init.name = as<std::string>(item["name"], "name");
        if (std::ranges::find(result, init.name, &ScanInit::name) != result.end())
            fail(item, std::format("duplicate initial condition '{}'", init.name));

        if (item["region"])
            init.spec.region = parse_region(item["region"]);
        if (item["radius"])
            init.spec.radius = as<uint32_t>(item["radius"], "radius");
        if (item["outer_state"])
            init.spec.outer_state = static_cast<ca::State>(
                as<unsigned>(item["outer_state"], "outer_state"));

        auto weights = item["weights"];
        if (!weights)
            fail(item, "initial condition without weights");
        if (weights.IsScalar() && weights.as<std::string>() == "uniform")
        {
            init.uniform_weights = true;
            init.spec.weights.clear();
        }
        else
            init.spec.weights = as<std::vector<uint32_t>>(weights, "weights");

        result.push_back(std::move(init));
    }
    return result;
}

auto parse_sizes(const YAML::Node& node) -> std::vector<ca::Size>
{
    if (!node.IsSequence())
        fail(node, "'sizes' must be a list");
    auto result = std::vector<ca::Size>{};
    for (const auto& item : node)
    {
        if (item.IsScalar())
        {
            auto n = as<uint32_t>(item, "size");
            result.push_back({n, n});
        }
        else
        {
            auto wh = as<std::vector<uint32_t>>(item, "size");
            if (wh.size() != 2)
                fail(item, "a size must be N or [width, height]");
            result.push_back({wh[0], wh[1]});
        }
        if (result.back().cell_count() == 0)
            fail(item, "empty field size");
    }
    return result;
}

auto parse_seeds(const YAML::Node& node) -> std::vector<uint64_t>
{
    if (node.IsMap() && node["count"])
    {
        auto count = as<uint64_t>(node["count"], "seed count");
        auto result = std::vector<uint64_t>(count);
        for (uint64_t i=0; i<count; ++i)
            result[i] = i + 1;
        return result;
    }
    return as<std::vector<uint64_t>>(node, "seeds");
}

auto parse_metrics(const YAML::Node& node) -> std::vector<std::string>
{
    auto known = ca::metrics::metric_names();
    if (!node)
        return {known.begin(), known.end()};

    auto result = as<std::vector<std::string>>(node, "metrics");
    for (const auto& name : result)
        if (std::ranges::find(known, name) == known.end())
            fail(node, std::format("unknown metric '{}'", name));
    return result;
}

auto required(const YAML::Node& root, const char* key) -> YAML::Node
{
    auto node = root[key];
    if (!node)
        fail(root, std::format("'{}' is missing", key));
    return node;
}

} // anonymous namespace


auto ScanInit::for_states(uint8_t state_count) const
    -> std::optional<ca::InitSpec>
{
    auto result = spec;
    if (uniform_weights)
        result.weights.assign(state_count, 1);
    if (result.weights.size() > state_count || result.outer_state >= state_count)
        return std::nullopt;
    return result;
}

auto parse_scan_config(std::string_view yaml, const fs::path& base_dir)
    -> ScanConfig
{
    auto root = YAML::Node{};
    try {
        root = YAML::Load(std::string{yaml});
    }
    catch (const YAML::Exception& e) {
        throw std::runtime_error(std::format("Scan config: {}", e.what()));
    }
    if (!root.IsMap())
        throw std::runtime_error("Scan config: expected a map at the top level");

    auto config = ScanConfig{
        .name = as<std::string>(required(root, "name"), "name"),
        .rules = parse_rules(required(root, "rules"), base_dir),
        .inits = parse_inits(required(root, "initial_conditions")),
        .sizes = parse_sizes(required(root, "sizes")),
        .seeds = parse_seeds(required(root, "seeds")),
        .steps = as<uint32_t>(required(root, "steps"), "steps"),
        .time_bins = root["time_bins"]
            ? as<uint32_t>(root["time_bins"], "time_bins")
            : 16u,
        .metrics = parse_metrics(root["metrics"])
    };

    if (config.steps == 0)
        fail(root["steps"], "steps must be positive");
    if (config.time_bins == 0 || config.time_bins > config.steps)
        fail(root, "time_bins must be in [1, steps]");

    for (const auto& init : config.inits)
        if (!init.uniform_weights)
            try {
                ca::validate(init.spec, 255);
            }
            catch (const std::exception& e) {
                throw std::runtime_error(std::format(
                    "Scan config: initial condition '{}': {}",
                    init.name, e.what()));
            }

    return config;
}

auto load_scan_config(const fs::path& path) -> ScanConfig
{
    auto in = std::ifstream{path};
    if (!in)
        throw std::runtime_error(
            std::format("Can't open scan config '{}'", path.string()));
    auto text = std::stringstream{};
    text << in.rdbuf();
    return parse_scan_config(text.str(), path.parent_path());
}

} // namespace ca_gold_pan
