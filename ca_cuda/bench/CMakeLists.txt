cmake_minimum_required(VERSION 3.20)

project(ca_cuda-bench LANGUAGES CXX)

find_package(Threads REQUIRED)

add_executable(ca_cuda-bench bench_batch.cpp)

target_link_libraries(ca_cuda-bench
    PRIVATE
        ca_cuda::lib
        Threads::Threads)
