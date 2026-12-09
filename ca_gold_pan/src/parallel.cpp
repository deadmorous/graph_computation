/** @file
 * @brief Processing items in chunks on several threads, in a deterministic order.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "ca_gold_pan/parallel.hpp"

#include <algorithm>
#include <atomic>
#include <exception>
#include <mutex>
#include <thread>
#include <vector>


namespace ca_gold_pan {

auto worker_count(unsigned thread_count) -> unsigned
{
    if (thread_count == 0)
        thread_count = std::max(1u, std::thread::hardware_concurrency());
    return thread_count;
}

auto process_in_chunks(
    size_t count,
    unsigned thread_count,
    const std::function<void(size_t i, unsigned worker)>& work,
    const std::function<void(size_t begin, size_t end)>& chunk_done,
    std::stop_token stop) -> bool
{
    auto workers = worker_count(thread_count);
    auto chunk_size = std::max<size_t>(256, size_t{workers} * 16);

    for (size_t begin=0; begin<count; begin+=chunk_size)
    {
        auto end = std::min(begin + chunk_size, count);
        auto next = std::atomic<size_t>{begin};
        auto error = std::exception_ptr{};
        auto error_mutex = std::mutex{};

        auto worker_loop = [&](unsigned worker)
        {
            for (;;)
            {
                if (stop.stop_requested())
                    return;
                auto i = next.fetch_add(1);
                if (i >= end)
                    return;
                try {
                    work(i, worker);
                }
                catch (...) {
                    auto lock = std::scoped_lock{error_mutex};
                    if (!error)
                        error = std::current_exception();
                    next = end;
                }
            }
        };

        {
            auto threads = std::vector<std::jthread>{};
            auto n = static_cast<unsigned>(
                std::min<size_t>(workers, end - begin));
            for (unsigned w=1; w<n; ++w)
                threads.emplace_back(worker_loop, w);
            worker_loop(0);
        }

        if (error)
            std::rethrow_exception(error);
        if (stop.stop_requested())
            return false;

        if (chunk_done)
            chunk_done(begin, end);
    }
    return true;
}

} // namespace ca_gold_pan
