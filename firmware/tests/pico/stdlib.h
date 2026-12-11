/* Host-side NOR fixture for ice_flash.c. */
#pragma once
#include <stdbool.h>
#include <stdint.h>
#define MIN(a,b) ((a)<(b)?(a):(b))
#define GPIO_OUT 1
typedef uint32_t absolute_time_t;
void gpio_init(unsigned p);
void gpio_put(unsigned p,bool value);
bool gpio_get(unsigned p);
void gpio_set_dir(unsigned p,int dir);
void gpio_pull_down(unsigned p);
void gpio_disable_pulls(unsigned p);
void busy_wait_at_least_cycles(unsigned cycles);
void busy_wait_us_32(unsigned delay);
uint32_t time_us_32(void);
absolute_time_t make_timeout_time_ms(unsigned t);
bool time_reached(absolute_time_t end);
