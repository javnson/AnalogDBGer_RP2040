#include "engine.h"
#include "probe_profile.h"
#include "swd.h"
#include <string.h>
#include "pico/stdlib.h"

enum { TCK = XDS_TCK, TMS = XDS_TMS, TDI = XDS_TDI, TDO = XDS_TDO };
static const uint32_t outputs = (1u << TCK) | (1u << TMS) | (1u << TDI);
enum { RESET = 1, IDLE, SDR, SIR, PDR, PIR, E1DR = 8, E1IR, E2DR, E2IR, SELDR, SELIR, UDR, UIR, CDR, CIR };
static const uint8_t next[18][2] = {
    [RESET] = {IDLE, RESET}, [IDLE] = {IDLE, SELDR}, [SELDR] = {CDR, SELIR}, [SELIR] = {CIR, RESET},
    [CDR] = {SDR, E1DR},     [SDR] = {SDR, E1DR},    [E1DR] = {PDR, UDR},    [PDR] = {PDR, E2DR},
    [E2DR] = {SDR, UDR},     [UDR] = {IDLE, SELDR},  [CIR] = {SIR, E1IR},    [SIR] = {SIR, E1IR},
    [E1IR] = {PIR, UIR},     [PIR] = {PIR, E2IR},    [E2IR] = {SIR, UIR},    [UIR] = {IDLE, SELDR},
};
static uint8_t route[18][18], state;
static unsigned half_us;
static bool connected, trst, trst_level;
static uint16_t u16(const uint8_t *p) { return p[0] | ((uint16_t)p[1] << 8); }
static uint32_t u32(const uint8_t *p) { return u16(p) | ((uint32_t)u16(p + 2) << 16); }
static bool valid(unsigned s) { return s && s < 18 && s != 7; }

static bool pulse(bool tms, bool tdi) {
    gpio_put_masked((1u << TMS) | (1u << TDI), ((uint32_t)tms << TMS) | ((uint32_t)tdi << TDI));
    if (half_us)
        busy_wait_us_32(half_us);
    bool tdo = gpio_get(TDO);
    gpio_put(TCK, true);
    if (half_us)
        busy_wait_us_32(half_us);
    gpio_put(TCK, false);
    state = next[state][tms];
    return tdo;
}
static void reset_tap(void) {
    for (unsigned i = 0; i < 6; i++)
        pulse(true, true);
    state = RESET;
}
static void go(unsigned to) {
    if (to == RESET) {
        reset_tap();
        return;
    }
    while (state != to)
        pulse(route[state][to], true);
}
// TMSC transitions with TCK high form 1149.7 escape sequences.
static void escape_tmsc(unsigned changes) {
    gpio_put(TMS, false);
    busy_wait_us_32(2);
    gpio_put(TCK, true);
    for (unsigned i = 0; i < changes; i++) {
        busy_wait_us_32(2);
        gpio_put(TMS, !(i & 1u));
    }
    busy_wait_us_32(2);
    gpio_put(TCK, false);
}
static void four_wire(void) {
    gpio_set_dir_out_masked(outputs);
    escape_tmsc(10);
    for (unsigned i = 0; i < 24; i++)
        pulse(true, true);
    pulse(false, true);
    escape_tmsc(6);
    for (unsigned i = 0; i < 36; i++)
        pulse(false, true);
    reset_tap();
}
static bool stable(unsigned s) {
    return s == IDLE || s == RESET || s == PIR || s == PDR || s == SDR || s == SIR;
}
static void clocks(unsigned count) {
    while (count--)
        pulse(state == RESET, true);
}
static bool trans_ok(unsigned via) { return via >= 1 && via <= 3; }
static void enter(unsigned shift, unsigned via) {
    if (via == 2)
        go(shift == SIR ? CIR : CDR);
    if (via == 3)
        go(IDLE);
    go(shift);
}

static void shift_bits(unsigned bits, unsigned shift, unsigned via, unsigned end, unsigned via_end,
                       unsigned pre, unsigned post, unsigned delay, const uint8_t *tdi, uint8_t *tdo,
                       bool fill) {
    enter(shift, via);
    unsigned total = pre + bits + post;
    for (unsigned i = 0; i < total; i++) {
        unsigned k = i - pre;
        bool data = k < bits;
        bool value = data && tdi ? (tdi[k / 8] >> (k % 8)) & 1 : (data ? fill : true);
        bool sampled = pulse(i + 1 == total && (end != shift || via_end != 1), value);
        if (data && tdo && sampled)
            tdo[k / 8] |= 1u << (k % 8);
    }
    if (via_end == 2)
        go(shift == SIR ? CIR : CDR);
    if (via_end == 3)
        go(IDLE);
    go(end);
    clocks(delay);
}

static int scan(const uint8_t *p, unsigned n, uint8_t *r) {
    unsigned op = p[0];
    unsigned header = op == 0x0a ? 16 : op == 0x0b ? 17 : 19;
    if (n < header)
        return -1;
    unsigned bits = u16(p + 1), shift = p[3], end = p[5], pre = u16(p + 7), post = u16(p + 9);
    unsigned delay = u16(p + 11), reps = u16(p + 13), bytes = (bits + 7) / 8;
    unsigned os = op == 0x0a ? 0 : u16(p + 15), is = op == 0x0c ? u16(p + 17) : 0;
    if (!bits || !reps || (shift != SDR && shift != SIR) || !valid(end) || !trans_ok(p[4]) ||
        !trans_ok(p[6]) || (delay && !stable(end)) || (op != 0x0a && os < bytes) ||
        (op == 0x0c && is < bytes) || n - header != (uint32_t)reps * os ||
        (uint32_t)reps * is > XDS_MAX - 4 || (uint64_t)reps * (pre + bits + post + delay) > 2000000)
        return -1;
    memset(r, 0, reps * is);
    for (unsigned i = 0; i < reps; i++)
        shift_bits(bits, shift, p[4], end, p[6], pre, post, delay, os ? p + header + i * os : NULL,
                   is ? r + i * is : NULL, p[15] != 0);
    return reps * is;
}

static int batch(const uint8_t *p, unsigned n, uint8_t *r, bool run) {
    unsigned pos = 1, written = 0, ticks = 0;
    while (pos < n) {
        unsigned cmd = p[pos++];
        if (!cmd)
            return pos == n ? (int)written : -1;
        if (cmd == 1 || cmd == 2) {
            if (n - pos < 3)
                return -1;
            unsigned end = p[pos], bits = u16(p + pos + 1), bytes = (bits + 7) / 8;
            pos += 3;
            if (!bits || !stable(end) || bytes > n - pos || bytes > XDS_MAX - 4 - written)
                return -1;
            if (run) {
                memset(r + written, 0, bytes);
                shift_bits(bits, cmd == 1 ? SIR : SDR, 1, end, 1, 0, 0, 0, p + pos, r + written, true);
            }
            pos += bytes;
            written += bytes;
        } else if (cmd == 3 || cmd == 4) {
            if (n - pos < (cmd == 3 ? 5u : 4u))
                return -1;
            unsigned cycles = u32(p + pos);
            pos += 4;
            if (cycles > 2000000 - ticks)
                return -1;
            ticks += cycles;
            unsigned end = cmd == 3 ? p[pos++] : 0;
            if (cmd == 3 && !valid(end))
                return -1;
            if (run) {
                if (cmd == 3)
                    go(IDLE);
                if (!stable(state))
                    return -1;
                clocks(cycles);
                if (cmd == 3)
                    go(end);
            }
        } else
            return -1;
    }
    return -1;
}

void xds_release(void) {
    gpio_set_dir_in_masked(outputs);
    connected = false;
    trst = false;
#ifndef FACTORY_BUILD
    xds_swd_release();
#endif
}
void xds_init(void) {
    const unsigned pins[] = {TCK, TMS, TDI, TDO};
    for (unsigned i = 0; i < 4; ++i) {
        gpio_init(pins[i]);
        gpio_disable_pulls(pins[i]);
    }
    for (unsigned from = 1; from < 18; from++) {
        if (!valid(from))
            continue;
        uint8_t queue[18] = {from};
        bool seen[18] = {0};
        seen[from] = true;
        unsigned head = 0, tail = 1;
        while (head < tail) {
            unsigned node = queue[head++];
            for (unsigned b = 0; b < 2; b++) {
                unsigned dest = next[node][b];
                if (seen[dest])
                    continue;
                seen[dest] = true;
                queue[tail++] = dest;
                route[from][dest] = node == from ? b : route[from][node];
            }
        }
    }
    half_us = 1;
    state = RESET;
    xds_release();
}

static unsigned port_ir, active_port;
static unsigned ambles[4];

static uint64_t scan_value(unsigned shift, unsigned bits, uint64_t value, unsigned via, unsigned end,
                           unsigned delay) {
    uint8_t in[8] = {0}, out[8];
    memcpy(out, &value, sizeof(out));
    shift_bits(bits, shift, via, end, 1, 0, 0, delay, out, in, true);
    uint64_t result;
    memcpy(&result, in, 8);
    return result;
}

static void route_begin(unsigned ir_bits, uint64_t ir_value) {
    scan_value(SIR, ir_bits, ir_value, 2, PIR, 0);
    go(CDR);
    go(PDR);
}
static void router_bypass(void) { scan_value(SIR, 6, 0x3f, 2, IDLE, 6); }
static int select_tap(const uint8_t *p, unsigned n, bool select) {
    if (n != (select ? 23u : 22u) || p[21] != 0x43 || (select && p[22] != 1))
        return -1;
    unsigned port = p[4];
    if ((port != 0x20 && port != 0x23) || (u32(p + 1) & 0xffffff))
        return -1;
    unsigned ir = port == 0x20 ? 38 : 4;
    uint64_t reg = (uint64_t)port << 24;
    if (select) {
        if (u32(p + 5) != ir || u32(p + 9) != 0 || u32(p + 13) != 1 || u32(p + 17) != 0)
            return -1;
        route_begin(6, 2);
        // ICEPick-C register address, readback, power/clock request, then TAP enable.
        scan_value(SDR, 32, reg, 1, PDR, 0);
        uint32_t status = scan_value(SDR, 32, reg, 2, PDR, 0);
        if ((status >> 24) != port)
            return -1;
        uint64_t power = reg | 0x80002008;
        scan_value(SDR, 32, power, 1, PDR, 0);
        scan_value(SDR, 32, power, 2, PDR, 0);
        scan_value(SDR, 32, reg, 1, PDR, 0);
        status = scan_value(SDR, 32, reg, 2, PDR, 0);
        if (!(status & 8))
            return -1;
        scan_value(SDR, 32, power | 0x100, 1, PDR, 0);
        scan_value(SDR, 32, 0, 2, PDR, 0);
        active_port = port;
        port_ir = ir;
    } else {
        if (active_port != port || u32(p + 5) || u32(p + 9) || u32(p + 13) || u32(p + 17))
            return -1;
        route_begin(port_ir + 6, ((uint64_t)2 << ir) | ((1ull << ir) - 1));
        scan_value(SDR, 33, (reg << 1) | 1, 1, PDR, 0);
        scan_value(SDR, 33, (reg << 1) | 1, 2, PDR, 0);
        scan_value(SDR, 33, ((reg | 0x80002008) << 1) | 1, 1, PDR, 0);
        go(IDLE);
        clocks(6);
        scan_value(SDR, 32, reg, 2, PDR, 0);
        scan_value(SDR, 32, reg, 2, PDR, 0);
        scan_value(SDR, 32, reg | 0x80002000, 1, PDR, 0);
        scan_value(SDR, 32, 0, 2, PDR, 0);
        active_port = port_ir = 0;
    }
    router_bypass();
    return 0;
}

// F28003x CPU has a 38-bit instruction register followed by ICEPick's 6-bit BYPASS.
static uint64_t c28_ir(unsigned instruction, uint32_t data) {
    return scan_value(SIR, 44, ((uint64_t)(0xfc0 | instruction) << 32) | data, 2, IDLE, 16);
}
static int c28_memory(const uint8_t *p, unsigned n, uint8_t *r, bool write) {
    if (active_port != 0x20 || n < (write ? 21u : 18u) || (!write && n != 18))
        return -1;
    uint32_t addr = u32(p + 1), end = u32(p + 5);
    // Reads put data after a four-byte status; writes carry a 21-byte request header.
    unsigned max_data = XDS_MAX - (write ? 21u : 4u);
    if (end <= addr || end > 0x400000 || end - addr > max_data / 2)
        return -1;
    unsigned size = 2 * (end - addr);
    if (write && n != 21 + size)
        return -1;
    if (p[9] != 1 || p[10] != 1 || p[11] != p[12] || p[11] > 1 || (p[17] != 16 && p[17] != 32) ||
        (u32(p + 13) != 1 && u32(p + 13) != 5))
        return -1;
    if (ambles[0] || ambles[1] != 6 || ambles[2] || ambles[3] != 1)
        return -1;
    uint32_t prefix = (p[11] ? 0x78000000u : 0x18000000u) | (u32(p + 13) << 24);
    unsigned offset = 0, previous = 0;
    while (addr < end) {
        unsigned width = (p[17] == 32 && !(addr & 1) && end - addr >= 2) ? 4 : 2;
        if (write) {
            uint32_t data = 0;
            memcpy(&data, p + 21 + offset, width);
            c28_ir(0x33, data);
            c28_ir(width == 4 ? 0x32 : 0x31, prefix | addr);
        } else {
            uint64_t sample = c28_ir(width == 4 ? 0x36 : 0x35, prefix | addr);
            if (previous) {
                if (!(sample & (1ull << 35)))
                    return -1;
                memcpy(r + offset - previous, &sample, previous);
            }
        }
        addr += width / 2;
        offset += width;
        previous = width;
    }
    uint64_t sample = c28_ir(0x3e, 0xaa);
    if (!write) {
        if (!(sample & (1ull << 35)))
            return -1;
        memcpy(r + size - previous, &sample, previous);
    }
    return write ? 0 : (int)size;
}

static int dispatch(const uint8_t *p, unsigned n, uint8_t *r) {
    if (!n)
        return -1;
    if (p[0] == 3 && n == 1) {
        // Wire compatibility revision and embedded (externally powered target) probe class.
        memcpy(r, (uint8_t[]){0x43, 0, 0, 3, 0x23, 0}, 6);
        return 6;
    }
    if (p[0] == 1 && n == 1) {
        gpio_put_masked(outputs, 1u << TMS);
        gpio_set_dir_out_masked(outputs);
        state = RESET;
        reset_tap();
        connected = true;
        trst = trst_level = false;
        active_port = port_ir = 0;
        memset(ambles, 0, sizeof(ambles));
        return 0;
    }
    if (!connected)
        return -1;
    switch (p[0]) {
    case 0x02:
        if (n != 1)
            return -1;
        xds_release();
        return 0;
    case 0x04: {
        if (n != 5)
            return -1;
        uint32_t d = u32(p + 1);
        if (d == 0xfffffffd || d == 0xfffffffe)
            d = 0;
        if (d > 34000)
            return -1;

#ifndef FACTORY_BUILD
        xds_swd_clock(17100 / (d + 1));
#endif
        half_us = (d + 17) / 34;
        return 0;
    }
    case 0x05: // Four-wire board: TMS reset substitutes for optional nTRST.
        if (n != 2 || p[1] > 1)
            return -1;
        trst_level = p[1];
        trst = !p[1];
        if (trst)
            reset_tap();
        return 0;
    case 0x06:
        if (n != 1)
            return -1;
        r[0] = trst_level;
        return 1;
    case 0x08:
        if (n != 1)
            return -1;
        r[0] = state;
        r[1] = r[2] = r[3] = 0;
        return 4;
    case 0x07:
        if (n != 5 || !stable(state) || u32(p + 1) > 2000000)
            return -1;
        clocks(u32(p + 1));
        return 0;
    case 0x09: {
        if (n != 9 || trst)
            return -1;
        unsigned target = u32(p + 1), via = u32(p + 5);
        if (!valid(target) || !trans_ok(via))
            return -1;
        if (via == 2) {
            if (target == IDLE || target == RESET)
                return -1; // No instruction/data path is specified.
            bool ir = target == SIR || target == PIR || target == E1IR || target == E2IR ||
                      target == SELIR || target == UIR || target == CIR;
            go(ir ? CIR : CDR);
        } else if (via == 3)
            go(IDLE);
        go(target);
        return 0;
    }
    case 0x0a:
    case 0x0b:
    case 0x0c:
        return trst ? -1 : scan(p, n, r);
    case 0x0d:
        if (n != 17)
            return -1;
        for (unsigned i = 0; i < 4; i++)
            ambles[i] = u32(p + 1 + 4 * i);
        return 0;
    case 0x1a:
        return n == 1 ? 0 : -1; // No SWO capture is active.
    case 0x49:
        // Fixed session settings accepted by the CCS 21 F280039C attach path.
        // Other values require behaviour beyond this board's tested configuration.
        if (n != 9)
            return -1;
        return ((u32(p + 1) == 4 && u32(p + 5) == 1) || (u32(p + 1) == 5 && u32(p + 5) == 0)) ? 0 : -1;
    case 0x2d:
    case 0x2e:
        return select_tap(p, n, p[0] == 0x2d);
    case 0x2f:
        if (n != 1)
            return -1;
        gpio_set_dir_in_masked(outputs);
        return 0;
    case 0x33:
    case 0x34:
        return c28_memory(p, n, r, p[0] == 0x34);
    case 0x0e:
        return n == 2 && p[1] == 1 ? 0 : -1; // nSRST is unwired.
    case 0x0f:
    case 0x10:
    case 0x11:
    case 0x12:
    case 0x15:
    case 0x16:
    case 0x17:
    case 0x18:
    case 0x3a:
#if PROBE_PROFILE == PROFILE_TRIPLE
        return -1; // The HID interface owns the STM32 SWD pins.
#else
        return xds_swd_command(p, n, r);
#endif
    case 0x2b:
        if (n != 5 || u32(p + 1) != 1)
            return -1;
        four_wire();
        return 0;
    case 0x2c:
        if (n != 1)
            return -1;
        reset_tap();
        return 0;
    case 0x3b:
        if (trst || batch(p, n, r, false) < 0)
            return -1;
        return batch(p, n, r, true);
    case 0x3c: {
        if (n < 5 || u32(p + 1) != n - 5 || trst)
            return -1;
        unsigned s = state;
        for (unsigned i = 5; i < n; i++) {
            if (p[i] != next[s][0] && p[i] != next[s][1])
                return -1;
            s = p[i];
        }
        for (unsigned i = 5; i < n; i++)
            pulse(next[state][1] == p[i], true);
        return 0;
    }
    default:
        return -1;
    }
}
unsigned xds_execute(const uint8_t *p, unsigned n, uint8_t *reply) {
    int count = dispatch(p, n, reply + 4);
    memset(reply, count < 0 ? 0xff : 0, 4);
    return count < 0 ? 4 : (unsigned)count + 4;
}
