#pragma once

#define PROFILE_TRIPLE    5
#define PROFILE_XDS110    4
#define PROFILE_DUAL      1
#define PROFILE_AL_LINK   2
#define PROFILE_CMSIS_DAP 3

#include "board_pins.h"
#ifdef FACTORY_BUILD
// Feature flags and USB identity are supplied by the selected factory recipe.
#elif PROBE_PROFILE == PROFILE_TRIPLE
#define PROBE_HAS_AL_LINK 1
#define PROBE_HAS_DAP 1
#define PROBE_PRODUCT "Pico AL-Link CMSIS-DAP XDS110"
#define PROBE_USB_REV 0x7933
#elif PROBE_PROFILE == PROFILE_DUAL
#define PROBE_HAS_AL_LINK 1
#define PROBE_HAS_DAP 1
#define PROBE_PRODUCT "Pico AL-Link + CMSIS-DAP"
// Keep the Windows INF hardware IDs in sync with this revision.
#define PROBE_USB_REV 0x7921
#elif PROBE_PROFILE == PROFILE_AL_LINK
#define PROBE_HAS_AL_LINK 1
#define PROBE_HAS_DAP 0
#define PROBE_PRODUCT "Pico AL-Link"
#define PROBE_USB_REV 0x7922
#elif PROBE_PROFILE == PROFILE_CMSIS_DAP
#define PROBE_HAS_AL_LINK 0
#define PROBE_HAS_DAP 1
#define PROBE_PRODUCT "Pico CMSIS-DAP"
#define PROBE_USB_REV 0x7923
#elif PROBE_PROFILE == PROFILE_XDS110
#define PROBE_HAS_AL_LINK 0
#define PROBE_HAS_DAP 0
#define PROBE_PRODUCT "Pico XDS110 JTAG prototype"
#define PROBE_USB_REV 0x0100
#else
#error "Select a valid PROBE_PROFILE in CMake"
#endif

#ifndef FACTORY_BUILD
#if PROBE_PROFILE == PROFILE_TRIPLE || PROBE_PROFILE == PROFILE_XDS110
#define PROBE_USB_VID 0x0451
#define PROBE_USB_PID 0xbef3
#elif PROBE_HAS_AL_LINK
#define PROBE_USB_VID 0x336c
#define PROBE_USB_PID 0x1001
#else
// pid.codes shared in-house test ID. Use an assigned VID/PID for distribution.
#define PROBE_USB_VID 0x1209
#define PROBE_USB_PID 0x0001
#endif

#endif

#define PROBE_HAS_DAP_BULK (PROBE_PROFILE == PROFILE_DUAL)
