cmake_minimum_required(VERSION 3.24)
project(HuxerPAGSDKSmoke LANGUAGES CXX)
find_package(HuxerPAG CONFIG REQUIRED)
enable_testing()

if (HuxerPAG_BACKEND STREQUAL "metal")
    enable_language(OBJCXX)
    add_executable(pag_sdk_smoke metal.mm)
    set_target_properties(pag_sdk_smoke PROPERTIES OBJCXX_STANDARD 17 OBJCXX_STANDARD_REQUIRED ON)
    target_compile_options(pag_sdk_smoke PRIVATE -fobjc-arc)
else ()
    add_executable(pag_sdk_smoke smoke.cpp)
endif ()
target_compile_features(pag_sdk_smoke PRIVATE cxx_std_17)
target_link_libraries(pag_sdk_smoke PRIVATE HuxerPAG::pag)
if (WIN32)
    add_custom_command(TARGET pag_sdk_smoke POST_BUILD
        COMMAND "${CMAKE_COMMAND}" -E copy_if_different
            $<TARGET_RUNTIME_DLLS:pag_sdk_smoke> $<TARGET_FILE_DIR:pag_sdk_smoke>
        COMMAND_EXPAND_LISTS VERBATIM
    )
elseif (EMSCRIPTEN)
    configure_file("${HuxerPAG_WEB_HOST_JS}" huxer-pag-web-host.js COPYONLY)
    set_target_properties(pag_sdk_smoke PROPERTIES SUFFIX ".html")
    target_link_options(pag_sdk_smoke PRIVATE --shell-file "${CMAKE_CURRENT_SOURCE_DIR}/web.html"
        -sWASM_ASYNC_COMPILATION=0)
    if (PAG_TEST_FONT)
        target_compile_definitions(pag_sdk_smoke PRIVATE PAG_TEST_FONT)
        configure_file("${PAG_TEST_FONT}" pag-test.ttf COPYONLY)
        target_link_options(pag_sdk_smoke PRIVATE -sFORCE_FILESYSTEM=1)
    endif ()
endif ()
add_test(NAME pag_sdk_smoke COMMAND pag_sdk_smoke)
set_tests_properties(pag_sdk_smoke PROPERTIES SKIP_RETURN_CODE 77)
