cmake_minimum_required(VERSION 3.16)
project(javabdd_buddy_jni LANGUAGES C)

find_package(JNI REQUIRED)

set(BUDDY_SOURCES
    buddy_jni.c
    buddy/src/bddio.c
    buddy/src/bddop.c
    buddy/src/bvec.c
    buddy/src/cache.c
    buddy/src/fdd.c
    buddy/src/imatrix.c
    buddy/src/kernel.c
    buddy/src/pairs.c
    buddy/src/prime.c
    buddy/src/reorder.c
    buddy/src/tree.c
    buddy/src/trace.c
)

add_library(buddy SHARED ${BUDDY_SOURCES})
target_include_directories(buddy PRIVATE
    ${JNI_INCLUDE_DIRS}
    ${CMAKE_CURRENT_BINARY_DIR}/headers
    ${CMAKE_CURRENT_SOURCE_DIR}/buddy
    ${CMAKE_CURRENT_SOURCE_DIR}/buddy/src
)
target_compile_definitions(buddy PRIVATE
    SPECIALIZE_RELPROD
    SPECIALIZE_AND
    SPECIALIZE_OR
    SMALL_NODES
)

set_target_properties(buddy PROPERTIES
    C_STANDARD 99
    C_STANDARD_REQUIRED ON
    LIBRARY_OUTPUT_DIRECTORY ${CMAKE_CURRENT_BINARY_DIR}/native
    RUNTIME_OUTPUT_DIRECTORY ${CMAKE_CURRENT_BINARY_DIR}/native
    LIBRARY_OUTPUT_DIRECTORY_RELEASE ${CMAKE_CURRENT_BINARY_DIR}/native
    RUNTIME_OUTPUT_DIRECTORY_RELEASE ${CMAKE_CURRENT_BINARY_DIR}/native
)
