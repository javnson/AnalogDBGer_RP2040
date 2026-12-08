#pragma once
#include "tusb.h"

enum { UART_BRIDGE_CDC = PROBE_HAS_XDS };
void uart_bridge_init(void);
void uart_bridge_configure(const cdc_line_coding_t *coding);
void uart_bridge_task(void);
void uart_bridge_reset(void);
