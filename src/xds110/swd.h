#pragma once
#include <stdbool.h>
#include <stdint.h>
void xds_swd_release(void);
bool xds_swd_active(void);
void xds_swd_clock(unsigned khz);
int xds_swd_command(const uint8_t *command, unsigned size, uint8_t *result);
