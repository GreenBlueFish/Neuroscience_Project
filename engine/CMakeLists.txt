cmake_minimum_required(VERSION 3.18)
project(colengine LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_BUILD_TYPE Release)
endif()

set(PYBIND11_FINDPYTHON ON)
find_package(pybind11 CONFIG REQUIRED)
pybind11_add_module(_engine src/bindings.cpp)

# Every computer must round the same way, so multiply and add stay two operations.
if(MSVC)
  target_compile_options(_engine PRIVATE /fp:precise /W3)
else()
  target_compile_options(_engine PRIVATE -O3 -ffp-contract=off -Wall -Wextra)
endif()

install(TARGETS _engine DESTINATION colengine)
