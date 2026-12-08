#pragma once
#define PROBE_IO_RAW
#define PROBE_SM 0
#include "board_pins.h"
#define PROBE_PIN_SWCLK DAP_SWCLK
#define PROBE_PIN_SWDIO DAP_SWDIO
#define probe_info(...) ((void)0)
#define probe_debug(...) ((void)0)
#define probe_dump(...) ((void)0)
