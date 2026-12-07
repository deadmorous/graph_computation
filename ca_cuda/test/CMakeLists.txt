cmake_minimum_required(VERSION 3.20)

project(ca_cuda-test LANGUAGES CXX)

enable_testing()

add_executable(ca_cuda-test test_batch.cpp)

target_link_libraries(ca_cuda-test
    PRIVATE
        GTest::gtest_main
        ca_cuda::lib)

include(GoogleTest)
gtest_discover_tests(ca_cuda-test)
