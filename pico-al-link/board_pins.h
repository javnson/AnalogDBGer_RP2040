#pragma once
#ifdef FACTORY_BUILD
#include "factory_config.h"
#else
#define AL_TDI 16
#define AL_TDO 17
#define AL_TCK 18
#define AL_TMS 19
#define XDS_TCK 10
#define XDS_TMS 11
#define XDS_TDI 12
#define XDS_TDO 13
#define DAP_SWCLK 2
#define DAP_SWDIO 3
#define CDC_TX 0
#define CDC_RX 1
#define CDC_UART_INDEX 0
#endif
