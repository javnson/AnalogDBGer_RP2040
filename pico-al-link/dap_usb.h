#pragma once
#include <stdint.h>
#include <stdbool.h>
enum { DAP_OUT = 0x01, DAP_IN = 0x81 };
void dap_reset(void);
bool dap_receive(uint8_t port);
bool dap_reply(uint8_t port, unsigned size);
