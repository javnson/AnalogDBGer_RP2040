#include <string.h>
#include "pico/stdlib.h"
#include "pico/unique_id.h"
#include "tusb.h"
#include "dap_usb.h"
#include "device/usbd_pvt.h"

#include "activity.h"
#if PROBE_HAS_AL_LINK
enum { TDI = AL_TDI, TDO = AL_TDO, TCK = AL_TCK, TMS = AL_TMS };
#endif
enum { DATA_OUT = 0x06, DATA_IN = 0x82, CONFIG_OUT = 0x08, MPS = 64 };
enum {
    AL_ENDPOINT_COUNT = 3 + 2 * PROBE_HAS_DAP_BULK,
    INTERFACE_LEN = 9 + AL_ENDPOINT_COUNT * 7,
    CONFIG_LEN = TUD_CONFIG_DESC_LEN + PROBE_HAS_AL_LINK * INTERFACE_LEN
                 + PROBE_HAS_DAP * TUD_HID_INOUT_DESC_LEN
};
#if PROBE_HAS_DAP
static const uint8_t hid_report[] = { TUD_HID_REPORT_DESC_GENERIC_INOUT(MPS) };
const uint8_t *tud_hid_descriptor_report_cb(uint8_t instance) {
    return instance == 0 ? hid_report : NULL;
}
#endif
#if PROBE_PROFILE != PROFILE_TRIPLE
static const tusb_desc_device_t device = {
    .bLength = sizeof(device), .bDescriptorType = TUSB_DESC_DEVICE, .bcdUSB = 0x0200,
    .bMaxPacketSize0 = 64, .idVendor = PROBE_USB_VID, .idProduct = PROBE_USB_PID,
    .bcdDevice = PROBE_USB_REV, .iManufacturer = 1, .iProduct = 2, .iSerialNumber = 3, .bNumConfigurations = 1
};
static const uint8_t config[] = {
    TUD_CONFIG_DESCRIPTOR(1, PROBE_HAS_AL_LINK + PROBE_HAS_DAP, 0, CONFIG_LEN, 0, 100),
#if PROBE_HAS_AL_LINK
    9, TUSB_DESC_INTERFACE, 0, 0, AL_ENDPOINT_COUNT, TUSB_CLASS_VENDOR_SPECIFIC, 0, 0, 4,
    7, TUSB_DESC_ENDPOINT, DATA_IN, TUSB_XFER_BULK, MPS, 0, 0,
    7, TUSB_DESC_ENDPOINT, DATA_OUT, TUSB_XFER_BULK, MPS, 0, 0,
    7, TUSB_DESC_ENDPOINT, CONFIG_OUT, TUSB_XFER_BULK, MPS, 0, 0,
#if PROBE_HAS_DAP_BULK
    7, TUSB_DESC_ENDPOINT, DAP_OUT, TUSB_XFER_BULK, MPS, 0, 0,
    7, TUSB_DESC_ENDPOINT, DAP_IN, TUSB_XFER_BULK, MPS, 0, 0,
#endif
#endif
#if PROBE_HAS_DAP
    TUD_HID_INOUT_DESCRIPTOR(PROBE_HAS_AL_LINK, 5, HID_ITF_PROTOCOL_NONE, sizeof(hid_report), 0x03, 0x83, MPS, 1)
#endif
};
_Static_assert(sizeof(config) == CONFIG_LEN, "USB configuration length mismatch");
const uint8_t *tud_descriptor_device_cb(void) { return (const uint8_t *)&device; }
const uint8_t *tud_descriptor_configuration_cb(uint8_t index) { return index == 0 ? config : NULL; }
const uint16_t *tud_descriptor_string_cb(uint8_t index, uint16_t lang) {
    (void)lang;
    static uint16_t buf[32];
    // The AL-only and dual profiles share a VID/PID but use different Windows driver stacks.
    static char serial[2 * PICO_UNIQUE_BOARD_ID_SIZE_BYTES + sizeof("-AL")];
    if (index == 3 && !serial[0]) {
        pico_get_unique_board_id_string(serial, sizeof(serial));
#if PROBE_PROFILE == PROFILE_AL_LINK
        strcat(serial, "-AL");
#endif
    }
    const char *strings[] = {"", "RP2040 lab", PROBE_PRODUCT, serial, "AL-Link", "CMSIS-DAP"};
    if (index >= sizeof(strings) / sizeof(strings[0])) return NULL;
    size_t len = index ? strlen(strings[index]) : 1;
    buf[0] = (TUSB_DESC_STRING << 8) | (2 + 2 * len);
    if (!index) buf[1] = 0x0409;
    else for (size_t i = 0; i < len; ++i) buf[i+1] = strings[index][i];
    return buf;
}

#endif

#if PROBE_HAS_AL_LINK
// Keep OUT flowing while the host finishes its write before posting its IN read.
enum { SLOTS = 256 };
static uint8_t replies[SLOTS][MPS], lengths[SLOTS], data_buf[MPS], cfg_buf[MPS];
static unsigned head, count, delay_us;
static bool rx_armed, tx_armed, configured;
static const uint32_t outputs = (1u << TCK) | (1u << TDI) | (1u << TMS);

static void reset(uint8_t port) {
    (void)port;
#if PROBE_HAS_DAP
    dap_reset();
#endif
    count = head = 0;
    rx_armed = tx_armed = configured = false;
    delay_us = 3;
    gpio_set_dir_in_masked(outputs);
}
static void init(void) { reset(0); }
static void pump(uint8_t port) {
    if (count && !tx_armed)
        tx_armed = usbd_edpt_xfer(port, DATA_IN, replies[head], lengths[head]);
    if (count < SLOTS && !rx_armed)
        rx_armed = usbd_edpt_xfer(port, DATA_OUT, data_buf, MPS);
}
#ifndef FACTORY_BUILD
#define AL_INTERFACE (PROBE_PROFILE == PROFILE_TRIPLE ? 3 : 0)
#endif
static uint16_t open_interface(uint8_t port, const tusb_desc_interface_t *desc, uint16_t len) {
    if (desc->bInterfaceNumber != AL_INTERFACE) return 0;
    if (len < INTERFACE_LEN || desc->bInterfaceClass != TUSB_CLASS_VENDOR_SPECIFIC) return 0;
    const uint8_t *ptr = (const uint8_t *)desc + 9;
    for (int i = 0; i < AL_ENDPOINT_COUNT; ++i, ptr += 7)
        if (!usbd_edpt_open(port, (const tusb_desc_endpoint_t *)ptr)) return 0;
    if (!usbd_edpt_xfer(port, CONFIG_OUT, cfg_buf, MPS)) return 0;
#if PROBE_HAS_DAP_BULK
    if (!dap_receive(port)) return 0;
#endif
    pump(port);
    return INTERFACE_LEN;
}
static uint8_t frame(uint8_t bits) {
    uint32_t data = ((bits & 1u) << TMS) | (((bits >> 1) & 1u) << TDI);
    gpio_put_masked((1u << TMS) | (1u << TDI), data);
    gpio_put(TCK, (bits >> 2) & 1u);
    busy_wait_us_32(delay_us);
    return gpio_get(TDO);
}
static bool transfer(uint8_t port, uint8_t ep, xfer_result_t result, uint32_t size) {
    if (result != XFER_RESULT_SUCCESS || size > MPS) return false;
    switch (ep) {
#if PROBE_HAS_DAP_BULK
    case DAP_OUT: return dap_reply(port, size);
    case DAP_IN: return dap_receive(port);
#endif
    case CONFIG_OUT:
        configured = size == 2 && cfg_buf[0] == 1;
        if (configured) {
            ACTIVITY(AL_BUSY);
            // Limit fastest setting to <=500 kHz during bring-up.
            delay_us = 1u + cfg_buf[1] / 96u;
            gpio_set_dir_out_masked(outputs);
        } else gpio_set_dir_in_masked(outputs);
        return usbd_edpt_xfer(port, CONFIG_OUT, cfg_buf, MPS);
    case DATA_OUT: {
        rx_armed = false;
        if (!size) break;
        if (configured) ACTIVITY(AL_BUSY);
        unsigned tail = (head + count) % SLOTS;
        for (unsigned i = 0; i < size; ++i) {
            uint8_t lo = 0, hi = 0;
            if (configured) {
                lo = frame(data_buf[i]);
                hi = frame(data_buf[i] >> 4);
            }
            replies[tail][i] = lo | (hi << 4);
        }
        lengths[tail] = size;
        ++count;
        break;
    }
    case DATA_IN:
        tx_armed = false;
        head = (head + 1) % SLOTS;
        --count;
        break;
    default: return false;
    }
    pump(port);
    return true;
}
static bool control(uint8_t port, uint8_t stage, const tusb_control_request_t *request) {
    (void)port; (void)stage; (void)request;
    return false;
}
const usbd_class_driver_t *usbd_app_driver_get_cb(uint8_t *n) {
    static const usbd_class_driver_t driver = {
        .name = "AL-Link direct", .init = init, .reset = reset, .open = open_interface,
        .control_xfer_cb = control, .xfer_cb = transfer
    };
    *n = 1;
    return &driver;
}
#elif !defined(FACTORY_BUILD)
// HID-only builds have no vendor class driver to initialise the SWD engine.
void tud_mount_cb(void) { dap_reset(); }
void tud_umount_cb(void) { dap_reset(); }
#endif

void al_gpio_init(void) {
#if PROBE_HAS_AL_LINK
    gpio_init(TDI);
    gpio_init(TDO);
    gpio_init(TCK);
    gpio_init(TMS);
    gpio_disable_pulls(TDO);
    gpio_put(TMS, true);
#endif
}
#if PROBE_PROFILE != PROFILE_TRIPLE
int main(void) {
    al_gpio_init();
    tusb_init();
    for (;;) tud_task();
}

#endif
