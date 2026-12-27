# The C++ side of VibeStrings. So far: the reader of exported instruments, for the plug-in to come, and a tool that shows them.
cmake_minimum_required(VERSION 3.16)
project(VibeStringsCpp LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

add_library(vibestrings_file INTERFACE)
target_include_directories(vibestrings_file INTERFACE adapters)

add_executable(inspect_instrument tools/inspect_instrument.cpp)
target_link_libraries(inspect_instrument PRIVATE vibestrings_file)
if(MSVC)
  target_compile_options(inspect_instrument PRIVATE /W4)
else()
  target_compile_options(inspect_instrument PRIVATE -Wall -Wextra)
endif()
