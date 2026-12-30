cmake_minimum_required(VERSION 3.20)

project(ca-lib LANGUAGES CXX)

add_library(ca-lib STATIC
    cycle_replay.cpp
    dull.cpp
    init_islands.cpp
    initial_state.cpp
    metrics/basic.cpp
    metrics/context_entropy.cpp
    metrics/damage.cpp
    metrics/growth.cpp
    metrics/metric.cpp
    metrics/periods.cpp
    metrics/spatial.cpp
    metrics/temporal.cpp
    record.cpp
    rule_code.cpp
    rule_analysis.cpp
    run.cpp
    step.cpp
    sum_rule.cpp)

add_library(ca::lib ALIAS ca-lib)



if (GRAPH_COMPUTATION_SANITIZE_ADDRESS)
    target_compile_options(ca-lib
        PRIVATE
            -fsanitize=address)
    target_link_libraries(ca-lib
        PRIVATE
            -lasan)
endif()



target_include_directories(ca-lib
    PUBLIC
        "${CMAKE_CURRENT_LIST_DIR}/../include")
