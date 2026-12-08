#pragma once
enum activity_led { AL_BUSY, DAP_BUSY, XDS_BUSY, UART_TX, UART_RX, LED_COUNT };
#ifdef FACTORY_BUILD
#include <stdint.h>
uint32_t activity_count(enum activity_led led);
void activity_init(void);
void activity_tick(void);
void activity_pulse(enum activity_led led);
#define ACTIVITY(led) activity_pulse(led)
#else
#define ACTIVITY(led) ((void)0)
#endif
