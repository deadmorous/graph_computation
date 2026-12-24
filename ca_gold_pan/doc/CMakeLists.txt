# PDF notes from the LaTeX sources here. latexmk runs in this directory, so relative
# \input and figures resolve against the sources, and writes the PDF and every auxiliary
# file into the build directory (-outdir), leaving the sources clean.

find_program(LATEXMK_EXECUTABLE latexmk)
if(NOT LATEXMK_EXECUTABLE)
    message(FATAL_ERROR "GRAPH_COMPUTATION_BUILD_DOC needs latexmk (and pdflatex)")
endif()

set(ca_gold_pan_doc_sources
    tag-statistics.tex
)

set(ca_gold_pan_doc_pdfs)
foreach(tex IN LISTS ca_gold_pan_doc_sources)
    get_filename_component(name ${tex} NAME_WE)
    set(pdf ${CMAKE_CURRENT_BINARY_DIR}/${name}.pdf)
    add_custom_command(
        OUTPUT ${pdf}
        COMMAND ${LATEXMK_EXECUTABLE} -pdf -interaction=nonstopmode -halt-on-error
                -file-line-error -outdir=${CMAKE_CURRENT_BINARY_DIR} ${tex}
        # latexmk leaves an up-to-date PDF alone (it compares contents), which would
        # keep it older than a touched source and rerun this command on every build.
        COMMAND ${CMAKE_COMMAND} -E touch ${pdf}
        WORKING_DIRECTORY ${CMAKE_CURRENT_SOURCE_DIR}
        DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/${tex}
        COMMENT "Building ${name}.pdf"
        VERBATIM)
    list(APPEND ca_gold_pan_doc_pdfs ${pdf})
endforeach()

add_custom_target(ca_gold_pan-doc ALL DEPENDS ${ca_gold_pan_doc_pdfs})
