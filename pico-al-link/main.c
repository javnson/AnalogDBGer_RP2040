#include <string.h>
#include "pico/stdlib.h"
#include "tusb.h"
#include "dap_usb.h"
#include "device/usbd_pvt.h"

enum { TDI = 16, TDO = 17, TCK = 18, TMS = 19 };
enum { DATA_OUT = 0x06, DATA_IN = 0x82, CONFIG_OUT = 0x08, MPS = 64 };
static const tusb_desc_device_t device = {
    .bLength = sizeof(device), .bDescriptorType = TUSB_DESC_DEVICE, .bcdUSB = 0x0200,
    .bMaxPacketSize0 = 64, .idVendor = 0x336c, .idProduct = 0x1001,
    .bcdDevice = 0x0100, .iManufacturer = 1, .iProduct = 2, .bNumConfigurations = 1
};
enum { INTERFACE_LEN = 9 + 5 * 7 };
static const uint8_t config[] = {
    TUD_CONFIG_DESCRIPTOR(1, 1, 0, 9 + INTERFACE_LEN, 0, 100),
    9, TUSB_DESC_INTERFACE, 0, 0, 5, TUSB_CLASS_VENDOR_SPECIFIC, 0, 0, 0,
    7, TUSB_DESC_ENDPOINT, DATA_IN, TUSB_XFER_BULK, MPS, 0, 0,
    7, TUSB_DESC_ENDPOINT, DATA_OUT, TUSB_XFER_BULK, MPS, 0, 0,
    7, TUSB_DESC_ENDPOINT, CONFIG_OUT, TUSB_XFER_BULK, MPS, 0, 0,
    7, TUSB_DESC_ENDPOINT, DAP_OUT, TUSB_XFER_BULK, MPS, 0, 0,
    7, TUSB_DESC_ENDPOINT, DAP_IN, TUSB_XFER_BULK, MPS, 0, 0
};
const uint8_t *tud_descriptor_device_cb(void) { return (const uint8_t *)&device; }
const uint8_t *tud_descriptor_configuration_cb(uint8_t index) { return index == 0 ? config : NULL; }
const uint16_t *tud_descriptor_string_cb(uint8_t index, uint16_t lang) {
    (void)lang;
    static uint16_t buf[32];
    const char *strings[] = {"", "RP2040 lab", "Pico AL-Link + CMSIS-DAP"};
    if (index >= 3) return NULL;
    size_t len = index ? strlen(strings[index]) : 1;
    buf[0] = (TUSB_DESC_STRING << 8) | (2 + 2 * len);
    if (!index) buf[1] = 0x0409;
    else for (size_t i = 0; i < len; ++i) buf[i+1] = strings[index][i];
    return buf;
}

// Keep OUT flowing while the host finishes its write before posting its IN read.
enum { SLOTS = 256 };
static uint8_t replies[SLOTS][MPS], lengths[SLOTS], data_buf[MPS], cfg_buf[MPS];
static unsigned head, count, delay_us;
static bool rx_armed, tx_armed, configured;
static const uint32_t outputs = (1u << TCK) | (1u << TDI) | (1u << TMS);

static void reset(uint8_t port) {
    (void)port;
    dap_reset();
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
static uint16_t open_interface(uint8_t port, const tusb_desc_interface_t *desc, uint16_t len) {
    if (len < INTERFACE_LEN || desc->bInterfaceClass != TUSB_CLASS_VENDOR_SPECIFIC) return 0;
    const uint8_t *ptr = (const uint8_t *)desc + 9;
    for (int i = 0; i < 5; ++i, ptr += 7)
        if (!usbd_edpt_open(port, (const tusb_desc_endpoint_t *)ptr)) return 0;
    if (!usbd_edpt_xfer(port, CONFIG_OUT, cfg_buf, MPS)) return 0;
    if (!dap_receive(port)) return 0;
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
    case DAP_OUT: return dap_reply(port, size);
    case DAP_IN: return dap_receive(port);
    case CONFIG_OUT:
        configured = size == 2 && cfg_buf[0] == 1;
        if (configured) {
            // Limit fastest setting to <=500 kHz during bring-up.
            delay_us = 1u + cfg_buf[1] / 96u;
            gpio_set_dir_out_masked(outputs);
        } else gpio_set_dir_in_masked(outputs);
        return usbd_edpt_xfer(port, CONFIG_OUT, cfg_buf, MPS);
    case DATA_OUT: {
        rx_armed = false;
        if (!size) break;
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
int main(void) {
    for (unsigned pin = TDI; pin <= TMS; ++pin) gpio_init(pin);
    gpio_disable_pulls(TDO);
    gpio_put(TMS, true);
    tusb_init();
    for (;;) tud_task();
}

