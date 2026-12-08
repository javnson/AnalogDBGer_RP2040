#include "activity.h"
#include "board_pins.h"
#include "pico/stdlib.h"

static const int8_t pins[LED_COUNT] = FACTORY_LED_PINS;
static const bool on_level[LED_COUNT] = FACTORY_LED_LEVELS;
static bool lit[LED_COUNT];
static uint32_t last[LED_COUNT], events[LED_COUNT];

void activity_init(void) {
    for (unsigned i = 0; i < LED_COUNT; ++i) {
        if (pins[i] < 0) continue;
        gpio_init(pins[i]);
        gpio_put(pins[i], !on_level[i]);
        gpio_set_dir(pins[i], GPIO_OUT);
    }
}

// All activity events run on the USB/main core outside interrupts.
void activity_pulse(enum activity_led led) {
    if (pins[led] < 0) return;
    gpio_put(pins[led], on_level[led]);
    ++events[led];
    lit[led] = true;
    last[led] = time_us_32();
}

void activity_tick(void) {
    uint32_t now = time_us_32();
    for (unsigned i = 0; i < LED_COUNT; ++i) {
        if (lit[i] && now - last[i] >= 50000u) {
            gpio_put(pins[i], !on_level[i]);
            lit[i] = false;
        }
    }
}

uint32_t activity_count(enum activity_led led) { return events[led]; }
