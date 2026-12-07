/** @file
 * @brief ca_gold_pan command-line tool.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca_gold_pan/scan.hpp"
#include "ca_gold_pan/scan_config.hpp"
#include "ca_gold_pan/version.hpp"

#include "ca/metrics/metric.hpp"

#include <chrono>
#include <charconv>
#include <filesystem>
#include <format>
#include <fstream>
#include <iostream>
#include <optional>
#include <string>
#include <string_view>
#include <vector>


namespace fs = std::filesystem;
using namespace std::string_view_literals;

namespace {

constexpr auto usage = R"(Usage:
  ca_gold_pan scan <config.yaml> -o <output_dir> [-j <threads>] [--force]
      Runs the scan described by the config. Writes to <output_dir>:
        config.yaml   copy of the config
        scan.json     scan metadata (code version, run count, timing)
        runs.jsonl    one JSON record per run
      -j      number of threads, default: all hardware threads
      --force write into a non-empty output directory, replacing files

  ca_gold_pan metrics
      Lists the available metrics.

  ca_gold_pan version
      Prints the code version.
)";

struct UsageError final : std::runtime_error
{
    using std::runtime_error::runtime_error;
};

struct ScanArgs final
{
    fs::path config;
    fs::path output_dir;
    unsigned threads{};
    bool force{};
};

auto parse_scan_args(std::span<char*> args) -> ScanArgs
{
    auto result = ScanArgs{};
    auto have_output = false;
    for (size_t i=0; i<args.size(); ++i)
    {
        auto arg = std::string_view{args[i]};
        auto value = [&]() -> std::string_view
        {
            if (i + 1 >= args.size())
                throw UsageError(std::format("{} needs a value", arg));
            return args[++i];
        };

        if (arg == "-o")
        {
            result.output_dir = value();
            have_output = true;
        }
        else if (arg == "-j")
        {
            auto v = value();
            auto [p, ec] = std::from_chars(v.data(), v.data() + v.size(), result.threads);
            if (ec != std::errc{} || p != v.data() + v.size())
                throw UsageError(std::format("invalid thread count '{}'", v));
        }
        else if (arg == "--force")
            result.force = true;
        else if (arg.starts_with('-'))
            throw UsageError(std::format("unknown option '{}'", arg));
        else if (result.config.empty())
            result.config = arg;
        else
            throw UsageError(std::format("unexpected argument '{}'", arg));
    }
    if (result.config.empty())
        throw UsageError("no config file");
    if (!have_output)
        throw UsageError("no output directory (-o)");
    return result;
}

auto now_utc() -> std::string
{
    auto now = std::chrono::floor<std::chrono::seconds>(
        std::chrono::system_clock::now());
    return std::format("{:%FT%TZ}", now);
}

auto scan(const ScanArgs& args) -> void
{
    auto config = ca_gold_pan::load_scan_config(args.config);
    auto runs = ca_gold_pan::expand_runs(config);

    if (fs::exists(args.output_dir) && !fs::is_empty(args.output_dir) && !args.force)
        throw std::runtime_error(std::format(
            "Output directory '{}' is not empty (use --force)",
            args.output_dir.string()));
    fs::create_directories(args.output_dir);
    fs::copy_file(
        args.config, args.output_dir / "config.yaml",
        fs::copy_options::overwrite_existing);

    auto out = std::ofstream{args.output_dir / "runs.jsonl"};
    if (!out)
        throw std::runtime_error("Can't write runs.jsonl");

    std::cerr << std::format(
        "Scan '{}': {} rules, {} runs, code version {}\n",
        config.name, config.rules.size(), runs.size(),
        ca_gold_pan::code_version());

    auto started = now_utc();
    auto t0 = std::chrono::steady_clock::now();
    auto elapsed = [&]
    {
        return std::chrono::duration<double>(
            std::chrono::steady_clock::now() - t0).count();
    };

    ca_gold_pan::run_scan(
        runs, config.metrics, args.threads,
        [&](const ca::Record& record) { out << ca::to_json(record) << '\n'; },
        [&](const ca_gold_pan::ScanProgress& p)
        {
            auto s = elapsed();
            std::cerr << std::format(
                "\r{}/{} runs, {:.1f} s, {:.0f} runs/s   ",
                p.done, p.total, s, p.done / std::max(s, 1e-9));
        });
    std::cerr << '\n';
    out.close();
    if (!out)
        throw std::runtime_error("Failed writing runs.jsonl");

    auto metrics = std::string{};
    for (const auto& m : config.metrics)
        metrics += (metrics.empty() ? "" : ",") + m;

    auto meta = ca::Record{};
    meta.set("name", config.name);
    meta.set("code_version", std::string{ca_gold_pan::code_version()});
    meta.set("config_file", fs::absolute(args.config).string());
    meta.set("metrics", metrics);
    meta.set("rule_count", static_cast<int64_t>(config.rules.size()));
    meta.set("run_count", static_cast<int64_t>(runs.size()));
    meta.set("started", started);
    meta.set("elapsed_s", elapsed());
    auto meta_out = std::ofstream{args.output_dir / "scan.json"};
    meta_out << ca::to_json(meta) << '\n';
}

} // anonymous namespace


int main(int argc, char* argv[])
{
    try {
        auto args = std::span{argv, static_cast<size_t>(argc)}.subspan(1);
        if (args.empty())
            throw UsageError("no command");

        auto command = std::string_view{args[0]};
        if (command == "scan")
            scan(parse_scan_args(args.subspan(1)));
        else if (command == "metrics")
        {
            for (auto name : ca::metrics::metric_names())
                std::cout << name << '\n';
        }
        else if (command == "version")
            std::cout << ca_gold_pan::code_version() << '\n';
        else if (command == "-h" || command == "--help" || command == "help")
            std::cout << usage;
        else
            throw UsageError(std::format("unknown command '{}'", command));
        return EXIT_SUCCESS;
    }
    catch (const UsageError& e) {
        std::cerr << "Error: " << e.what() << "\n\n" << usage;
        return EXIT_FAILURE;
    }
    catch (const std::exception& e) {
        std::cerr << "Error: " << e.what() << '\n';
        return EXIT_FAILURE;
    }
}
