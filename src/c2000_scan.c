// RAM-only JTAG diagnostic. Only IDCODE and BYPASS are selected; no target memory access.
#include <inttypes.h>
#include <stdio.h>
#include <string.h>
#include "pico/stdlib.h"
#include "hardware/watchdog.h"
#include "board_pins.h"

enum { TCK = XDS_TCK, TMS = XDS_TMS, TDI = XDS_TDI, TDO = XDS_TDO };
static const uint32_t outputs = (1u << TCK) | (1u << TMS) | (1u << TDI);

static unsigned clock_bit(bool tms, bool tdi, unsigned half_us) {
    gpio_put(TMS, tms);
    gpio_put(TDI, tdi);
    busy_wait_us_32(half_us);
    unsigned tdo = gpio_get(TDO);
    gpio_put(TCK, true);
    busy_wait_us_32(half_us);
    gpio_put(TCK, false);
    return tdo;
}

// IEEE 1149.7 short activation. TMSC is released before the falling edge
// that starts the target-driven TDO slot; sample before its rising edge.
static unsigned oscan_bit(bool tms, bool tdi, unsigned half_us) {
    gpio_put(TMS, !tdi);
    gpio_set_dir(TMS, GPIO_OUT);
    busy_wait_us_32(half_us);
    gpio_put(TCK, true);
    busy_wait_us_32(half_us);
    gpio_put(TCK, false);
    gpio_put(TMS, tms);
    busy_wait_us_32(half_us);
    gpio_put(TCK, true);
    busy_wait_us_32(half_us);
    gpio_set_dir(TMS, GPIO_IN);
    gpio_put(TCK, false);
    busy_wait_us_32(half_us);
    unsigned bit = gpio_get(TMS);
    gpio_put(TCK, true);
    busy_wait_us_32(half_us);
    gpio_put(TCK, false);
    return bit;
}

static void escape(unsigned changes, unsigned half_us) {
    gpio_put(TMS, 0);
    gpio_set_dir(TMS, GPIO_OUT);
    busy_wait_us_32(half_us);
    gpio_put(TCK, true);
    for (unsigned i = 0; i < changes; ++i) {
        busy_wait_us_32(half_us);
        gpio_put(TMS, !(i & 1u));
    }
    busy_wait_us_32(half_us);
    gpio_put(TCK, false);
}

enum scan_mode { RESET_DR, EXPLICIT_ID, BYPASS, JSCAN0, OSCAN1 };
static void scan(unsigned half_us, uint32_t marker, enum scan_mode mode) {
    uint32_t raw[4] = {0};
    unsigned (*bit)(bool, bool, unsigned) = mode == OSCAN1 ? oscan_bit : clock_bit;
    gpio_put_masked(outputs, 1u << TMS);
    gpio_set_dir_out_masked(mode == OSCAN1 ? outputs & ~(1u << TDI) : outputs);
    if (mode == JSCAN0 || mode == OSCAN1) {
        escape(10, half_us);
        for (unsigned i = 0; i < 24; ++i) clock_bit(true, false, half_us);
        clock_bit(false, false, half_us);
        escape(6, half_us);
        unsigned count = mode == OSCAN1 ? 12 : 36;
        uint64_t activation = mode == OSCAN1 ? 0x08c : 0;
        for (unsigned i = 0; i < count; ++i)
            clock_bit((activation >> i) & 1u, false, half_us);
    }
    for (unsigned i = 0; i < 8; ++i) bit(true, false, half_us);
    bit(false, false, half_us);  // Idle
    if (mode != RESET_DR) {
        bit(true, false, half_us);   // Select-DR
        bit(true, false, half_us);   // Select-IR
        bit(false, false, half_us);  // Capture-IR
        bit(false, false, half_us);  // Shift-IR
        unsigned ir = 0;
        for (unsigned i = 0; i < 6; ++i)
            ir |= bit(i == 5, mode == BYPASS || i == 2, half_us) << i;  // BYPASS=0x3f, IDCODE=0x04
        bit(true, false, half_us);
        bit(false, false, half_us);
        const char *names[] = {"reset", "explicit-ID", "BYPASS", "JScan0", "OScan1"};
        printf("mode=%s captured_ir=%02x ", names[mode], ir);
    }
    bit(true, false, half_us);
    bit(false, false, half_us);
    bit(false, false, half_us);
    for (unsigned i = 0; i < 128; ++i) {
        bool tdi = i < 32 && ((marker >> (i % 32)) & 1u);
        raw[i / 32] |= (uint32_t)bit(i == 127, tdi, half_us) << (i % 32);
    }
    bit(true, false, half_us);   // Update-DR
    bit(false, false, half_us);  // Idle
    if (mode == OSCAN1) escape(10, half_us);
    gpio_set_dir_in_masked(outputs);
    printf("half_us=%u marker=%08" PRIx32 " dr=%08" PRIx32 " %08" PRIx32
           " %08" PRIx32 " %08" PRIx32 "\n",
           half_us, marker, raw[0], raw[1], raw[2], raw[3]);
}

// Experimental XDS payload transport over the existing USB CDC diagnostic port.
// On entry the host sends 'x'. A session owns the pins until disconnect or timeout.
enum { XDS_FRAME_LIMIT = 256 };
static uint16_t le16(const uint8_t *bytes) {
    return (uint16_t)(bytes[0] | ((unsigned)bytes[1] << 8));
}

static void tap_reset(void) {
    for (unsigned i = 0; i < 6; ++i) clock_bit(true, false, 10);
}

static void xds_reply(bool success, const uint8_t *data, unsigned count) {
    putchar_raw(0x2a);
    putchar_raw((count + 4) & 0xff);
    putchar_raw((count + 4) >> 8);
    for (unsigned i = 0; i < 4; ++i) putchar_raw(success ? 0 : 0xff);
    for (unsigned i = 0; i < count; ++i) putchar_raw(data[i]);
    stdio_flush();
}

// Single scan from Reset or Idle through Capture, ending in Idle.
static bool xds_scan(const uint8_t *p, unsigned length, bool in_reset) {
    if (length < 19) return false;
    unsigned bits = le16(p + 1);
    unsigned count = (bits + 7) / 8;
    if (!bits || length != 19 + count || (p[3] != 3 && p[3] != 4) ||
        p[4] != 1 || p[5] != 2 || p[6] != 1 || le16(p + 7) || le16(p + 9) ||
        le16(p + 11) || le16(p + 13) != 1 ||
        le16(p + 15) != count || le16(p + 17) != count) return false;

    uint8_t tdo[XDS_FRAME_LIMIT] = {0};
    if (in_reset) clock_bit(false, false, 10);
    clock_bit(true, false, 10);  // Select-DR
    if (p[3] == 4) clock_bit(true, false, 10);  // Select-IR
    clock_bit(false, false, 10);  // Capture
    clock_bit(false, false, 10);  // Shift
    for (unsigned i = 0; i < bits; ++i) {
        bool tdi = (p[19 + i / 8] >> (i % 8)) & 1;
        tdo[i / 8] |= clock_bit(i + 1 == bits, tdi, 10) << (i % 8);
    }
    clock_bit(true, false, 10);   // Update
    clock_bit(false, false, 10);  // Idle
    xds_reply(true, tdo, count);
    return true;
}

static void xds_session(void) {
    uint8_t frame[XDS_FRAME_LIMIT];
    bool connected = false;
    bool in_reset = true;
    while (getchar_timeout_us(3000000) == 0x2a) {
        int low = getchar_timeout_us(250000);
        int high = getchar_timeout_us(250000);
        if (low < 0 || high < 0) break;
        unsigned size = low | ((unsigned)high << 8);
        for (unsigned i = 0; i < size; ++i) {
            int byte = getchar_timeout_us(250000);
            if (byte < 0) goto done;
            if (i < sizeof(frame)) frame[i] = (uint8_t)byte;
        }
        if (!size || size > sizeof(frame)) {
            xds_reply(false, NULL, 0);
            continue;
        }
        if (size == 1 && frame[0] == 0x01 && !connected) {
            gpio_put_masked(outputs, 1u << TMS);
            gpio_set_dir_out_masked(outputs);
            tap_reset();
            connected = true;
        } else if (size == 1 && frame[0] == 0x02 && connected) {
            gpio_set_dir_in_masked(outputs);
            xds_reply(true, NULL, 0);
            break;
        } else if (connected && size == 9 && frame[0] == 0x09 &&
                   !memcmp(frame + 2, (const uint8_t[]){0,0,0,1,0,0,0}, 7) &&
                   (frame[1] == 1 || frame[1] == 2)) {
            if (frame[1] == 1) tap_reset();
            else if (in_reset) clock_bit(false, false, 10);
            in_reset = frame[1] == 1;
        } else if (connected && frame[0] == 0x0c && xds_scan(frame, size, in_reset)) {
            in_reset = false;
            continue;  // The scan returned the captured TDO bytes.
        } else {
            xds_reply(false, NULL, 0);
            continue;
        }
        xds_reply(true, NULL, 0);
    }
done:
    gpio_set_dir_in_masked(outputs);
}

int main(void) {
    const unsigned pins[] = {TCK, TMS, TDI, TDO};
    for (unsigned i = 0; i < count_of(pins); ++i) {
        unsigned pin = pins[i];
        gpio_init(pin);
        gpio_disable_pulls(pin);
    }
    stdio_init_all();
    for (;;) {
        int ch = getchar_timeout_us(50000);
        if (ch == '?') printf("C2000_SCAN GP%d=TCK GP%d=TMS GP%d=TDI GP%d=TDO\n", TCK, TMS, TDI, TDO);
        if (ch == 'i') {
            scan(20, 0xa596c31d, RESET_DR);
            scan(10, 0x596ac3e1, RESET_DR);
            scan(5, 0xc3a51967, RESET_DR);
            puts("END");
        }
        if (ch == 'd') {
            for (unsigned i = 0; i < count_of(pins); ++i) {
                unsigned pin = pins[i];
                gpio_pull_down(pin);
                busy_wait_us_32(100);
                unsigned down = gpio_get(pin);
                gpio_pull_up(pin);
                busy_wait_us_32(100);
                unsigned up = gpio_get(pin);
                gpio_disable_pulls(pin);
                printf("GP%u weak_down=%u weak_up=%u\n", pin, down, up);
            }
            gpio_pull_down(TDO);
            scan(10, 0x596ac3e1, RESET_DR);
            scan(10, 0x596ac3e1, EXPLICIT_ID);
            scan(10, 0x596ac3e1, BYPASS);
            scan(10, 0x596ac3e1, JSCAN0);
            gpio_disable_pulls(TDO);
            scan(10, 0x596ac3e1, OSCAN1);
            scan(5, 0xa596c31d, OSCAN1);
            puts("END");
        }
        if (ch == 'x') xds_session();
        if (ch == 'r') watchdog_reboot(0, 0, 10);
    }
}
