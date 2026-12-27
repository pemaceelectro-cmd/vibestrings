# The VibeStrings plug-in, with iPlug2: VST3, CLAP and a standalone application.
#
#   cd cpp/iplug2
#   cmake --preset vs2026
#   cmake --build --preset release            the result is in build/plugin/out
#
# iPlug2, with the VST3 and CLAP SDKs, is expected in dependencies/iPlug2. -DIPLUG2_DIR=<path> takes another copy.
cmake_minimum_required(VERSION 3.21)
project(VibeStrings VERSION 0.1.0 LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
# iPlug2 links the static runtime: every library must do the same.
set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")

set(IPLUG2_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../../dependencies/iPlug2" CACHE PATH "iPlug2 root directory")
if(NOT EXISTS "${IPLUG2_DIR}/iPlug2.cmake")
  message(FATAL_ERROR "iPlug2 not found in ${IPLUG2_DIR}. See docs/PLUGIN.md.")
endif()

option(IPLUG_DEPLOY_PLUGINS "Copy the plug-ins to the folders of the system" OFF)
set(VIBESTRINGS_FORMATS APP VST3 CLAP CACHE STRING "Formats to build")

include(${IPLUG2_DIR}/iPlug2.cmake)
find_package(iPlug2 REQUIRED)

add_subdirectory(.. engine)

iplug_add_plugin(VibeStrings
  SOURCES
    VibeStrings.cpp
    VibeStrings.h
    Controls.cpp
    Controls.h
    Theme.h
    config.h
    resources/resource.h
  RESOURCES
    resources/fonts/Roboto-Regular.ttf
    resources/fonts/Roboto-Bold.ttf
  LINK
    vibestrings_player
  FORMATS ${VIBESTRINGS_FORMATS}
)

# The formats have the same name: each needs its own place for the files that the linker writes beside them, or they fail in a parallel build.
foreach(format app vst3 clap)
  if(TARGET VibeStrings-${format})
    set_target_properties(VibeStrings-${format} PROPERTIES ARCHIVE_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/lib/${format}")
    # The controls open their right-click menu themselves (Controls.cpp): that of IGraphics stays closed in the VST3 hosts that have none of
    # their own. IGraphics.cpp must see it too, and does not read config.h.
    target_compile_definitions(VibeStrings-${format} PRIVATE IGRAPHICS_NO_CONTEXT_MENU)
  endif()
endforeach()
