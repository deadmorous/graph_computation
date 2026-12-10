cmake_minimum_required(VERSION 3.20)

project(ca_gold_pan LANGUAGES CXX)

find_package(Threads REQUIRED)

set(CA_GOLD_PAN_VERSION_CPP "${CMAKE_CURRENT_BINARY_DIR}/version.cpp")

# Runs on every build, but rewrites version.cpp only when the version changes.
add_custom_target(ca_gold_pan_version
    COMMAND ${CMAKE_COMMAND}
        -DSRC=${GRAPH_COMPUTATION_CXX_ROOT_DIR}
        -DOUT=${CA_GOLD_PAN_VERSION_CPP}
        -P ${CMAKE_CURRENT_LIST_DIR}/../cmake/version.cmake
    BYPRODUCTS ${CA_GOLD_PAN_VERSION_CPP}
    VERBATIM)

add_library(ca_gold_pan-lib STATIC
    batch.cpp
    parallel.cpp
    recipe.cpp
    rule_family.cpp
    scan.cpp
    scan_config.cpp
    ${CA_GOLD_PAN_VERSION_CPP})

add_library(ca_gold_pan::lib ALIAS ca_gold_pan-lib)

add_dependencies(ca_gold_pan-lib ca_gold_pan_version)

target_include_directories(ca_gold_pan-lib
    PUBLIC
        "${CMAKE_CURRENT_LIST_DIR}/../include")

target_link_libraries(ca_gold_pan-lib
    PUBLIC
        ca::lib
    PRIVATE
        gc_app::lib
        yaml-cpp::yaml-cpp
        Threads::Threads)

add_executable(ca_gold_pan main.cpp)

target_link_libraries(ca_gold_pan
    PRIVATE
        ca_gold_pan::lib)

if (GRAPH_COMPUTATION_SANITIZE_ADDRESS)
    foreach(target ca_gold_pan-lib ca_gold_pan)
        target_compile_options(${target} PRIVATE -fsanitize=address)
        target_link_libraries(${target} PRIVATE -lasan)
    endforeach()
endif()
