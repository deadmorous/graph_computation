cmake_minimum_required(VERSION 3.20)

# The Python side of ca_gold_pan: the extension module _ca_gold_pan (nanobind),
# the launcher script `ca_gold_pan`, and the pytest suite.
#
# Choose the interpreter with -DPython_EXECUTABLE=<repo>/.venv/bin/python
# (see setup_venv.sh).

find_package(Python 3.12 REQUIRED COMPONENTS Interpreter Development.Module)

add_subdirectory(
    ${GRAPH_COMPUTATION_CXX_ROOT_DIR}/3p/nanobind
    ${CMAKE_BINARY_DIR}/3p/nanobind)

set(CA_GOLD_PAN_PYTHON_MODULE_DIR "${CMAKE_CURRENT_BINARY_DIR}/module")
set(CA_GOLD_PAN_PYTHON_PACKAGE_DIR "${CMAKE_CURRENT_SOURCE_DIR}")

nanobind_add_module(_ca_gold_pan bindings.cpp)

target_link_libraries(_ca_gold_pan
    PRIVATE
        ca_gold_pan::lib
        gc_app::lib)

set_target_properties(_ca_gold_pan
    PROPERTIES
        LIBRARY_OUTPUT_DIRECTORY "${CA_GOLD_PAN_PYTHON_MODULE_DIR}")

# nanobind is third-party code: no warnings as errors in its library, and its
# headers are system headers for our code.
set_target_properties(nanobind-static
    PROPERTIES
        COMPILE_WARNING_AS_ERROR OFF
        SYSTEM ON)

# gc_visual of this build, if built, is the default for `ca_gold_pan show`.
if(GRAPH_COMPUTATION_BUILD_VISUAL)
    set(CA_GOLD_PAN_GC_VISUAL_DEFAULT
        ": \"\${CA_GOLD_PAN_GC_VISUAL:=${CMAKE_BINARY_DIR}/gc_visual/src/gc_visual}\"; export CA_GOLD_PAN_GC_VISUAL")
else()
    set(CA_GOLD_PAN_GC_VISUAL_DEFAULT "")
endif()

# The launcher runs the package with the interpreter CMake was given, so the
# virtual environment needn't be activated.
configure_file(
    launcher.sh.in
    "${CMAKE_CURRENT_BINARY_DIR}/ca_gold_pan"
    FILE_PERMISSIONS
        OWNER_READ OWNER_WRITE OWNER_EXECUTE
        GROUP_READ GROUP_EXECUTE
        WORLD_READ WORLD_EXECUTE
    @ONLY)

add_test(
    NAME ca_gold_pan-pytest
    COMMAND "${Python_EXECUTABLE}" -m pytest -q -p no:cacheprovider
        "${CMAKE_CURRENT_SOURCE_DIR}/tests")
set_tests_properties(ca_gold_pan-pytest
    PROPERTIES
        ENVIRONMENT
            "PYTHONPATH=${CA_GOLD_PAN_PYTHON_PACKAGE_DIR}:${CA_GOLD_PAN_PYTHON_MODULE_DIR};CA_GOLD_PAN_LAUNCHER=${CMAKE_CURRENT_BINARY_DIR}/ca_gold_pan;CA_GOLD_PAN_GC_CLI=${CMAKE_BINARY_DIR}/gc_cli/gc_cli")
