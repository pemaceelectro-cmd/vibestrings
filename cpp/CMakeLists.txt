# The C++ side of VibeStrings: the reader of exported instruments, the engine that plays them, and their tools.
#
#   cmake -S cpp -B build/cpp -DCMAKE_BUILD_TYPE=Release && cmake --build build/cpp --config Release
cmake_minimum_required(VERSION 3.16)
project(VibeStringsCpp LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_BUILD_TYPE Release)
endif()

# The sums over the modes of a body are two to three times faster with AVX2, which processors have had since about 2013. A build with it does
# not run on older ones.
option(VIBESTRINGS_AVX2 "Use AVX2 and FMA" ON)

function(vibestrings_flags target)
  if(MSVC)
    target_compile_options(${target} PRIVATE /W4 /permissive- /utf-8 $<$<BOOL:${VIBESTRINGS_AVX2}>:/arch:AVX2 /fp:contract>)
  else()
    target_compile_options(${target} PRIVATE -Wall -Wextra $<$<BOOL:${VIBESTRINGS_AVX2}>:-mavx2 -mfma>)
  endif()
endfunction()

add_library(vibestrings_file INTERFACE)
target_include_directories(vibestrings_file INTERFACE ${CMAKE_CURRENT_SOURCE_DIR}/adapters)

find_package(Threads REQUIRED)

add_library(vibestrings_engine STATIC
  engine/BoardKernel.cpp engine/Bowed.cpp engine/Electrics.cpp engine/Engine.cpp engine/Hand.cpp engine/Helper.cpp engine/Keyboards.cpp engine/Person.cpp engine/Plucked.cpp
  engine/Room.cpp engine/Section.cpp engine/Placement.cpp engine/StringKernel.cpp engine/Strings.cpp)
target_include_directories(vibestrings_engine PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/engine)
target_link_libraries(vibestrings_engine PUBLIC vibestrings_file Threads::Threads $<$<BOOL:${WIN32}>:avrt>)
set_target_properties(vibestrings_engine PROPERTIES POSITION_INDEPENDENT_CODE ON)
vibestrings_flags(vibestrings_engine)

# What a plug-in needs around the engine, without any plug-in library.
add_library(vibestrings_player STATIC adapters/Player.cpp)
target_link_libraries(vibestrings_player PUBLIC vibestrings_engine)
set_target_properties(vibestrings_player PROPERTIES POSITION_INDEPENDENT_CODE ON)
vibestrings_flags(vibestrings_player)

# A plug-in that takes this directory in only needs the libraries.
if(NOT CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR)
  return()
endif()

add_executable(inspect_instrument tools/inspect_instrument.cpp)
target_link_libraries(inspect_instrument PRIVATE vibestrings_file)
vibestrings_flags(inspect_instrument)

add_executable(play_instrument tools/play_instrument.cpp)
target_link_libraries(play_instrument PRIVATE vibestrings_engine)
vibestrings_flags(play_instrument)

add_executable(measure_load tools/measure_load.cpp)
target_link_libraries(measure_load PRIVATE vibestrings_player)
vibestrings_flags(measure_load)

add_executable(stress tests/stress.cpp)
target_link_libraries(stress PRIVATE vibestrings_engine)
vibestrings_flags(stress)

add_executable(player tests/player.cpp)
target_link_libraries(player PRIVATE vibestrings_player)
vibestrings_flags(player)

add_executable(room tests/room.cpp)
target_link_libraries(room PRIVATE vibestrings_engine)
vibestrings_flags(room)

add_executable(play_scene tools/play_scene.cpp)
target_link_libraries(play_scene PRIVATE vibestrings_player)
vibestrings_flags(play_scene)

add_executable(sustain tests/sustain.cpp)
target_link_libraries(sustain PRIVATE vibestrings_engine)
vibestrings_flags(sustain)
