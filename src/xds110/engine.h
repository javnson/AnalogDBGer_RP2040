#pragma once
#include <stdbool.h>
#include <stdint.h>
enum { XDS_MAX = 4104 };
void xds_init(void);
void xds_release(void);
// Returns response payload length including the four-byte status.
unsigned xds_execute(const uint8_t *request, unsigned length, uint8_t *response);
