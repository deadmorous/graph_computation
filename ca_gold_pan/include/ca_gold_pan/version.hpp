/** @file
 * @brief Version of the code a scan was made with.
 *
 * Copyright (C) 2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#pragma once

#include <string_view>


namespace ca_gold_pan {

/// `git describe --always --dirty` of the repository at build time;
/// "-dirty" means there were uncommitted changes. "unknown" outside git.
auto code_version() -> std::string_view;

} // namespace ca_gold_pan
