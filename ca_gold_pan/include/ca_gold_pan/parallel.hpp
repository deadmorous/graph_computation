/** @file
 * @brief Processing items in chunks on several threads, in a deterministic order.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include <cstddef>
#include <functional>
#include <stop_token>


namespace ca_gold_pan {

/// Number of worker threads for `thread_count` (0 means all hardware threads).
auto worker_count(unsigned thread_count) -> unsigned;

/// Calls `work(i, worker)` for every item `i` in `[0, count)`, on
/// `worker_count(thread_count)` threads; `worker` is the index of the calling
/// worker, in `[0, worker_count(thread_count))`, so each worker can keep its
/// own state. Items are processed in chunks: all workers work on a chunk, then
/// `chunk_done(begin, end)` is called on the calling thread, chunks in order.
/// This keeps memory bounded and lets the caller consume results in order.
///
/// The first exception thrown by `work` stops the chunk and is rethrown;
/// so is an exception from `chunk_done`. If `stop` is requested, no more
/// items are started, and the function returns `false` after the current
/// chunk's workers finish (without calling `chunk_done` for that chunk).
/// Returns `true` when all items are done.
auto process_in_chunks(
    size_t count,
    unsigned thread_count,
    const std::function<void(size_t i, unsigned worker)>& work,
    const std::function<void(size_t begin, size_t end)>& chunk_done,
    std::stop_token stop = {}) -> bool;

} // namespace ca_gold_pan
