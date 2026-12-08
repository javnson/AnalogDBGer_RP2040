#include "swd.h"
#include "engine.h"
#include "DAP_config.h"
#include "DAP.h"
#include "probe.h"
#include <string.h>

static bool active, attached, acquired;
static unsigned frequency = 1000;
static uint32_t select_value;
static bool transfer(unsigned flags, uint32_t *value) {
    for (unsigned i = 0; i < 64; i++) {
        unsigned ack = SWD_Transfer(flags, value);
        if (ack != DAP_TRANSFER_WAIT)
            return ack == DAP_TRANSFER_OK;
    }
    return false;
}
static void reset_line(void) {
    static const uint8_t ones[8] = {255, 255, 255, 255, 255, 255, 255, 255};
    static const uint8_t select_swd[2] = {0x9e, 0xe7}, idle = 0;
    SWJ_Sequence(64, ones);
    SWJ_Sequence(16, select_swd);
    SWJ_Sequence(64, ones);
    SWJ_Sequence(8, &idle);
}
bool xds_swd_active(void) { return active; }
void xds_swd_clock(unsigned khz) {
    frequency = khz ? khz : 1;
    if (active)
        probe_set_swclk_freq(frequency);
}
void xds_swd_release(void) {
    if (active)
        probe_deinit();
    active = attached = acquired = false;
}
static int batch(const uint8_t *p, unsigned n, uint8_t *r, bool run) {
    unsigned i = 1, w = 0;
    while (i < n) {
        unsigned cmd = p[i++];
        if (cmd == 0)
            return i == n ? (int)w : -1;
        if (!(cmd & 1))
            return -1;
        unsigned request = (cmd >> 1) & 15;
        uint32_t data = 0;
        if (request & DAP_TRANSFER_RnW) {
            if (w + 4 > XDS_MAX - 4)
                return -1;
            if (run) {
                if (!transfer(request, &data))
                    return -1;
                memcpy(r + w, &data, 4);
            }
            w += 4;
        } else {
            if (n - i < 4)
                return -1;
            memcpy(&data, p + i, 4);
            i += 4;
            if (run) {
                if (!transfer(request, &data))
                    return -1;
                if (request == 8)
                    select_value = data;
            }
        }
    }
    return -1;
}

int xds_swd_command(const uint8_t *p, unsigned n, uint8_t *r) {
    uint32_t data = 0;
    if (p[0] == 0x17 && n == 1) {
        if (!active) {
            DAP_Setup();
            probe_init();
            active = true;
        }
        reset_line();
        probe_set_swclk_freq(frequency);
        attached = acquired = false;
        select_value = 0;
        return 0;
    }
    if (!active)
        return -1;
    switch (p[0]) {
    case 0x18:
        if (n != 1)
            return -1;
        xds_swd_release();
        return 0;
    case 0x0f:
        if (n != 1 || !transfer(DAP_TRANSFER_RnW, &data))
            return -1;
        memcpy(r, &data, 4);
        attached = true;
        return 4;
    case 0x10:
        if (n != 1)
            return -1;
        attached = acquired = false;
        return 0;
    case 0x11:
        if (n != 1 || !attached)
            return -1;
        acquired = true;
        return 0;
    case 0x12:
        if (n != 1 || !attached)
            return -1;
        acquired = false;
        return 0;
    case 0x15:
    case 0x16: {
        bool read = p[0] == 0x15;
        if (n != (read ? 4u : 8u) || !acquired || p[1] > 1 || (p[3] & 3))
            return -1;
        bool ap = p[1] == 0;
        if (ap) {
            uint32_t select = ((uint32_t)p[2] << 24) | (p[3] & 0xf0) | (select_value & 15u);
            if (select != select_value && !transfer(8, &select))
                return -1;
            select_value = select;
        } else if (p[3] > 12)
            return -1;
        unsigned request = (p[3] & 12) | (ap ? DAP_TRANSFER_APnDP : 0) | (read ? DAP_TRANSFER_RnW : 0);
        if (!read)
            memcpy(&data, p + 4, 4);
        if (!transfer(request, &data))
            return -1;
        if (ap && read && !transfer(12 | DAP_TRANSFER_RnW, &data))
            return -1;
        if (!ap && !read && p[3] == 8)
            select_value = data;
        if (read)
            memcpy(r, &data, 4);
        return read ? 4 : 0;
    }
    case 0x3a:
        if (!acquired || batch(p, n, r, false) < 0)
            return -1;
        return batch(p, n, r, true);
    default:
        return -1;
    }
}
