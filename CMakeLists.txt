cmake_minimum_required(VERSION 3.20)

enable_testing()

project(graph_computations LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_COMPILE_WARNING_AS_ERROR ON)
set(CMAKE_CXX_FLAGS
    "${CMAKE_CXX_FLAGS} -Wall -Wextra -Wno-missing-field-initializers")

set(GRAPH_COMPUTATION_CXX_ROOT_DIR ${CMAKE_CURRENT_LIST_DIR})

list(APPEND CMAKE_MODULE_PATH "${CMAKE_CURRENT_LIST_DIR}/cmake")

option(GRAPH_COMPUTATION_SANITIZE_ADDRESS "Enable address sanitizer" OFF)

option(GRAPH_COMPUTATION_BUILD_PYTHON "Build the Python module and command of ca_gold_pan" OFF)
if(GRAPH_COMPUTATION_BUILD_PYTHON)
    # Static libraries linked into the Python module (a shared object) must be
    # position independent.
    set(CMAKE_POSITION_INDEPENDENT_CODE ON)
endif()

option(GRAPH_COMPUTATION_BUILD_DOC "Build the PDF notes of ca_gold_pan/doc (needs latexmk)" OFF)

add_subdirectory(lib_config)

include(cmake/gc_build_lib_config.cmake)

add_subdirectory(gc)
add_subdirectory(agc_app)
add_subdirectory(agc_app_rt)
add_subdirectory(agc_perf)
add_subdirectory(agc_rt)
add_subdirectory(ca)
add_subdirectory(ca_gold_pan)

option(GRAPH_COMPUTATION_BUILD_CUDA "Build the CUDA backend of the ca library (ca_cuda)" OFF)
if(GRAPH_COMPUTATION_BUILD_CUDA)
    if(NOT DEFINED CMAKE_CUDA_ARCHITECTURES)
        set(CMAKE_CUDA_ARCHITECTURES native)
    endif()
    enable_language(CUDA)
    find_package(CUDAToolkit REQUIRED)
    # The CUDA host compiler may be an older GCC than the C++ compiler (CUDA
    # 12.6 supports GCC up to 13). Keep its library directories, with an older
    # libstdc++, out of links, which use the C++ compiler's libstdc++.
    foreach(dir IN LISTS CMAKE_CUDA_IMPLICIT_LINK_DIRECTORIES)
        if(dir MATCHES "/gcc/" AND NOT dir IN_LIST CMAKE_CXX_IMPLICIT_LINK_DIRECTORIES)
            list(REMOVE_ITEM CMAKE_CUDA_IMPLICIT_LINK_DIRECTORIES "${dir}")
        endif()
    endforeach()
    add_subdirectory(ca_cuda)
endif()
add_subdirectory(gc_app)
add_subdirectory(gc_cli)
add_subdirectory(gc_types)
option(GRAPH_COMPUTATION_BUILD_VISUAL "Build Qt-based visualisation targets" OFF)
if(GRAPH_COMPUTATION_BUILD_VISUAL)
    add_subdirectory(gc_visual)
    add_subdirectory(plot_visual)
endif()
add_subdirectory(sieve)

add_subdirectory(3p)
