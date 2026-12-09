/** @file
 * @brief TODO: Brief docstring.
 *
 * TODO: More documentation here
 *
 * Copyright (C) 2024-2026 MPK Software, St.-Petersburg, Russia
 *
 * @author Stepan Orlov <majorsteve@mail.ru>
 */

#include "gc_app/type_registry.hpp"

#include "gc_app/types/ca_init_spec.hpp"
#include "gc_app/types/cell2d_rules.hpp"

#include "gc_types/image.hpp"
#include "gc_types/palette.hpp"

namespace gc_app {

using namespace gc_types;

auto populate_type_registry(gc::TypeRegistry& result)
    -> void
{
    result.register_value("CaInitSpec", mpk::mix::value::type_of<CaInitSpec>());
    result.register_value("Cell2dRules", mpk::mix::value::type_of<Cell2dRules>());
    result.register_value("Color", mpk::mix::value::type_of<Color>());
    result.register_value("IndexedPalette", mpk::mix::value::type_of<IndexedPalette>());
    result.register_value("UintSize", mpk::mix::value::type_of<UintSize>());
}

} // namespace gc_app
