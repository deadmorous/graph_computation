cmake_minimum_required(VERSION 3.20)

add_subdirectory(src)
add_subdirectory(test)

if(GRAPH_COMPUTATION_BUILD_PYTHON)
    add_subdirectory(python)
endif()

if(GRAPH_COMPUTATION_BUILD_DOC)
    add_subdirectory(doc)
endif()
