#pragma once
#include <stdint.h>
enum { CONTROL, AL, DAP, XDS, UART, ICE, XVC };
enum { BAD = -1, DISABLED = -2, WRONG_STATE = -3, NO_CDONE = -4 };
void modules_init(void);
void set_mask(unsigned bits);
void modules_tick(void);
int execute(unsigned channel, unsigned op, const uint8_t *data, unsigned length, uint8_t *reply);
