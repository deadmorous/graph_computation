cmake_minimum_required(VERSION 3.20)

project(ca_cuda-lib LANGUAGES CXX CUDA)

add_library(ca_cuda-lib STATIC
    batch.cpp
    batch_kernel.cu)

add_library(ca_cuda::lib ALIAS ca_cuda-lib)

set_target_properties(ca_cuda-lib PROPERTIES
    CUDA_STANDARD 20
    CUDA_STANDARD_REQUIRED ON)

target_include_directories(ca_cuda-lib
    PUBLIC
        "${CMAKE_CURRENT_LIST_DIR}/../include")

target_link_libraries(ca_cuda-lib
    PUBLIC
        ca::lib
    PRIVATE
        CUDA::cudart)
