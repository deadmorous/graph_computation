cmake_minimum_required(VERSION 3.20)

project(ca-test LANGUAGES CXX)

enable_testing()

add_executable(
    ca-test
    test_cell_metrics.cpp
    test_context_entropy.cpp
    test_damage_growth.cpp
    test_dull.cpp
    test_init_islands.cpp
    test_initial_state.cpp
    test_periods.cpp
    test_record.cpp
    test_rng.cpp
    test_rule_analysis.cpp
    test_rule_code.cpp
    test_run.cpp
    test_spatial.cpp
    test_step.cpp
    test_temporal.cpp
    test_sum_rule.cpp)

target_link_libraries(
    ca-test
    PRIVATE
        GTest::gtest_main
        ca::lib
)

if (GRAPH_COMPUTATION_SANITIZE_ADDRESS)
    target_compile_options(ca-test
        PRIVATE
            -fsanitize=address)
    target_link_libraries(ca-test
        PRIVATE
            -lasan)
endif()

include(GoogleTest)
gtest_discover_tests(ca-test)
