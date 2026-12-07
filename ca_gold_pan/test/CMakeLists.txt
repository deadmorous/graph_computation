cmake_minimum_required(VERSION 3.20)

project(ca_gold_pan-test LANGUAGES CXX)

enable_testing()

add_executable(
    ca_gold_pan-test
    test_scan.cpp
    test_scan_config.cpp)

target_link_libraries(
    ca_gold_pan-test
    PRIVATE
        GTest::gtest_main
        ca_gold_pan::lib
)

target_compile_definitions(
    ca_gold_pan-test
    PRIVATE
        CA_GOLD_PAN_EXAMPLES_DIR="${GRAPH_COMPUTATION_CXX_ROOT_DIR}/examples/cell_aut")

if (GRAPH_COMPUTATION_SANITIZE_ADDRESS)
    target_compile_options(ca_gold_pan-test
        PRIVATE
            -fsanitize=address)
    target_link_libraries(ca_gold_pan-test
        PRIVATE
            -lasan)
endif()

include(GoogleTest)
gtest_discover_tests(ca_gold_pan-test)
