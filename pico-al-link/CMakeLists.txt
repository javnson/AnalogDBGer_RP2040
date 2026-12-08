cmake_minimum_required(VERSION 3.16)
include("${PICO_SDK_PATH}/external/pico_sdk_import.cmake")
project(pico_al_link C CXX ASM)
pico_sdk_init()
set(dap_source ${CMAKE_CURRENT_SOURCE_DIR}/../third_party/debugprobe)
add_executable(pico_al_link main.c dap_usb.c
    ${dap_source}/probe.c ${dap_source}/sw_dp_pio.c
    ${dap_source}/DAP.c ${dap_source}/DAP_vendor.c)
pico_generate_pio_header(pico_al_link ${dap_source}/probe.pio)
target_include_directories(pico_al_link PRIVATE ${dap_source})
target_include_directories(pico_al_link PRIVATE ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(pico_al_link PRIVATE pico_stdlib hardware_pio pico_unique_id tinyusb_device)
pico_add_extra_outputs(pico_al_link)

