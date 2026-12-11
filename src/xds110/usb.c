#include "engine.h"
#include "activity.h"
#include "probe_profile.h"
#include "pico/stdlib.h"
#include "pico/unique_id.h"
#include "hardware/structs/ssi.h"
#include "hardware/structs/ioqspi.h"
#include "pico/bootrom.h"
#if defined(FACTORY_BUILD) && PICO_NO_FLASH
#include "hardware/watchdog.h"
#endif
#ifndef FACTORY_BUILD
#include "hardware/dma.h"
#include "jtag_monitor.pio.h"
#endif
#include "tusb.h"
#if PROBE_UART_BRIDGE
#include "uart_bridge.h"
#endif
#include <stdio.h>
#include <string.h>

#ifndef FACTORY_BUILD
#define USB_COMPOSITE 1
#endif
static const tusb_desc_device_t device = {.bLength = 18,
                                          .bDescriptorType = TUSB_DESC_DEVICE,
                                          .bcdUSB = 0x0200,
                                          .bDeviceClass = USB_COMPOSITE ? 0xef : 0,
                                          .bDeviceSubClass = USB_COMPOSITE ? 2 : 0,
                                          .bDeviceProtocol = USB_COMPOSITE ? 1 : 0,
                                          .bMaxPacketSize0 = 64,
                                          .idVendor = PROBE_USB_VID,
                                          .idProduct = PROBE_USB_PID,
                                          .bcdDevice = PROBE_USB_REV,
                                          .iManufacturer = 1,
                                          .iProduct = 2,
                                          .iSerialNumber = 3,
                                          .bNumConfigurations = 1};
static const uint8_t config[] = {
#ifdef FACTORY_BUILD
#include "factory_usb.inc"
#elif PROBE_PROFILE == PROFILE_TRIPLE
    TUD_CONFIG_DESCRIPTOR(1, 5 + 2 * PROBE_UART_BRIDGE, 0, TUD_CONFIG_DESC_LEN + TUD_CDC_DESC_LEN + TUD_VENDOR_DESC_LEN
                          + 30 + TUD_HID_INOUT_DESC_LEN + PROBE_UART_BRIDGE * TUD_CDC_DESC_LEN, 0, 100),
    TUD_CDC_DESCRIPTOR(0, 4, 0x81, 16, 0x01, 0x84, 64),
    TUD_VENDOR_DESCRIPTOR(2, 5, 0x02, 0x83, 64),
    9, TUSB_DESC_INTERFACE, 3, 0, 3, TUSB_CLASS_VENDOR_SPECIFIC, 0, 0, 6,
    7, TUSB_DESC_ENDPOINT, 0x82, TUSB_XFER_BULK, 64, 0, 0,
    7, TUSB_DESC_ENDPOINT, 0x06, TUSB_XFER_BULK, 64, 0, 0,
    7, TUSB_DESC_ENDPOINT, 0x08, TUSB_XFER_BULK, 64, 0, 0,
    TUD_HID_INOUT_DESCRIPTOR(4, 7, HID_ITF_PROTOCOL_NONE,
                             sizeof((uint8_t[]){TUD_HID_REPORT_DESC_GENERIC_INOUT(64)}), 0x05, 0x85, 64, 1),
#if PROBE_UART_BRIDGE
    TUD_CDC_DESCRIPTOR(5, 8, 0x86, 8, 0x07, 0x87, 64),
#endif
#else
    TUD_CONFIG_DESCRIPTOR(1, 3, 0, TUD_CONFIG_DESC_LEN + TUD_CDC_DESC_LEN + TUD_VENDOR_DESC_LEN, 0, 100),
    TUD_CDC_DESCRIPTOR(0, 4, 0x81, 16, 0x01, 0x82, 64), TUD_VENDOR_DESCRIPTOR(2, 5, 0x02, 0x83, 64)
#endif
};
static char serial[9];
const uint8_t *tud_descriptor_device_cb(void) { return (const uint8_t *)&device; }
const uint8_t *tud_descriptor_configuration_cb(uint8_t index) { return index ? NULL : config; }
const uint16_t *tud_descriptor_string_cb(uint8_t index, uint16_t lang) {
    (void)lang;
    static uint16_t str[65];
    const char *strings[] = {NULL,
                             "AnalogDBGer",
                             PROBE_PRODUCT,
                             serial,
                             "Pico diagnostic console",
                             "Pico JTAG debug", PROBE_USB_VID == 0x0451 ? "PICO AL-Link" : "AL-Link",
                             "CMSIS-DAP", "Pico UART"};
    if (index == 0) {
        str[0] = 0x0304;
        str[1] = 0x0409;
        return str;
    }
    if (index >= sizeof(strings) / sizeof(*strings))
        return NULL;
    unsigned n = strlen(strings[index]);
    str[0] = 0x0300 | (2 + 2 * n);
    for (unsigned i = 0; i < n; i++)
        str[1 + i] = (uint8_t)strings[index][i];
    return str;
}

#if PROBE_HAS_XDS
static uint8_t request[XDS_MAX + 3], reply[XDS_MAX + 3], history[64];
static unsigned rx, tx, sent, history_count;
static uint8_t failed, failure_prefix[20], transition[9];
static unsigned failure_length;
static bool boot_requested;
static unsigned discard;
static absolute_time_t last_data;

static void clear_transport(void) {
    rx = tx = sent = discard = 0;
    xds_release();
}
#endif
void tud_umount_cb(void) {
#if PROBE_HAS_XDS
    clear_transport();
#endif
#if defined(FACTORY_BUILD) && PROBE_HAS_DAP && !PROBE_HAS_AL_LINK
    extern void dap_reset(void);
    dap_reset();
#endif
#if PROBE_UART_BRIDGE
    uart_bridge_reset();
#endif
}
#if CFG_TUD_CDC
void tud_cdc_line_coding_cb(uint8_t itf, cdc_line_coding_t const *coding) {
#if PROBE_UART_BRIDGE
    if (itf == UART_BRIDGE_CDC) {
        uart_bridge_configure(coding);
        return;
    }
#endif
#if PROBE_HAS_XDS
    if (itf == 0 && coding->bit_rate == 1200)
        boot_requested = true;
#endif
}
#endif
#if PROBE_HAS_XDS
static void bulk_task(void) {
    if (tx) {
        sent += tud_vendor_write(reply + sent, tx - sent);
        tud_vendor_write_flush();
        if (sent == tx)
            tx = sent = 0;
        return;
    }
    if ((rx || discard) && absolute_time_diff_us(last_data, get_absolute_time()) > 2000000) {
        rx = discard = 0;
    }
    unsigned avail = tud_vendor_available();
    if (!avail)
        return;
    last_data = get_absolute_time();
    if (discard) {
        uint8_t chunk[64];
        unsigned n = discard < sizeof(chunk) ? discard : sizeof(chunk);
        discard -= tud_vendor_read(chunk, n);
        return;
    }
    if (rx < 3) {
        rx += tud_vendor_read(request + rx, 3 - rx);
        if (rx < 3)
            return;
        if (request[0] != 0x2a) {
            rx = 0;
            return;
        }
    }
    unsigned n = request[1] | ((unsigned)request[2] << 8);
    if (n > XDS_MAX) {
        discard = n;
        rx = 0;
        memcpy(reply, (uint8_t[]){0x2a, 4, 0, 255, 255, 255, 255}, 7);
        tx = 7;
        return;
    }
    if (rx < 3 + n)
        rx += tud_vendor_read(request + rx, 3 + n - rx);
    if (rx != n + 3)
        return;
    ACTIVITY(XDS_BUSY);
    unsigned length = xds_execute(request + 3, n, reply + 3);
    if (n)
        history[history_count++ % sizeof(history)] = request[3];
    if (n == sizeof(transition) && request[3] == 9)
        memcpy(transition, request + 3, n);
    if (reply[3]) {
        failed = n ? request[3] : 255;
        failure_length = n < sizeof(failure_prefix) ? n : sizeof(failure_prefix);
        memcpy(failure_prefix, request + 3, failure_length);
    }
    reply[0] = 0x2a;
    reply[1] = length & 255;
    reply[2] = length >> 8;
    tx = length + 3;
    rx = 0;
}

#ifndef FACTORY_BUILD
// GP6..9 are always inputs. Capture one TCK rising edge per byte with DMA.
// Bits 1,2,3 are TMS,TDI,TDO. The sampler is armed separately from the debug port.
static uint8_t samples[65536];
static int dma_chan, sm;
static unsigned offset, remaining, position;
static bool armed;
static void monitor_init(void) {
    sm = pio_claim_unused_sm(pio1, true);
    offset = pio_add_program(pio1, &jtag_monitor_program);
    dma_chan = dma_claim_unused_channel(true);
    for (unsigned pin = 6; pin <= 9; pin++) {
        pio_gpio_init(pio1, pin);
        gpio_disable_pulls(pin);
    }
    pio_sm_config cfg = jtag_monitor_program_get_default_config(offset);
    sm_config_set_in_pins(&cfg, 6);
    sm_config_set_in_shift(&cfg, false, true, 4);
    sm_config_set_fifo_join(&cfg, PIO_FIFO_JOIN_RX);
    pio_sm_init(pio1, sm, offset, &cfg);
}
static void monitor_arm(void) {
    pio_sm_set_enabled(pio1, sm, false);
    dma_channel_abort(dma_chan);
    pio_sm_clear_fifos(pio1, sm);
    pio_sm_restart(pio1, sm);
    pio_sm_exec(pio1, sm, pio_encode_jmp(offset));
    dma_channel_config cfg = dma_channel_get_default_config(dma_chan);
    channel_config_set_transfer_data_size(&cfg, DMA_SIZE_8);
    channel_config_set_read_increment(&cfg, false);
    channel_config_set_write_increment(&cfg, true);
    channel_config_set_dreq(&cfg, pio_get_dreq(pio1, sm, false));
    dma_channel_configure(dma_chan, &cfg, samples, &pio1->rxf[sm], sizeof(samples), true);
    armed = true;
    pio_sm_set_enabled(pio1, sm, true);
}
#endif
static void console_task(void) {
#ifdef FACTORY_BUILD
    if (!tud_cdc_connected()) return;
#else
    if (!tud_cdc_connected()) {
        remaining = 0;
        return;
    }
    if (remaining) {
        unsigned n = tud_cdc_write(samples + position, remaining);
        position += n;
        remaining -= n;
        tud_cdc_write_flush();
        return;
    }
#endif
    if (!tud_cdc_available())
        return;
    int cmd = tud_cdc_read_char();
    if (cmd == 'B') {
        boot_requested = true;
#ifdef FACTORY_BUILD
    } else if (cmd == 'L') {
        char line[128];
        snprintf(line, sizeof(line), "AL=%lu DAP=%lu XDS=%lu TX=%lu RX=%lu GPIO=%08lx OE=%08lx\n",
                 (unsigned long)activity_count(AL_BUSY), (unsigned long)activity_count(DAP_BUSY),
                 (unsigned long)activity_count(XDS_BUSY), (unsigned long)activity_count(UART_TX),
                 (unsigned long)activity_count(UART_RX), (unsigned long)gpio_get_all(),
                 (unsigned long)sio_hw->gpio_oe);
        tud_cdc_write_str(line);
#if PICO_NO_FLASH
    } else if (cmd == 'R') {
        tud_disconnect();
        sleep_ms(650);
        watchdog_reboot(0, 0, 5);
        while (true) tight_loop_contents();
#endif
#endif
    } else if (cmd == '?') {
        char info[100];
        snprintf(info, sizeof(info), "Pico XDS JTAG %s count=%u last=%02x failed=%02x\n", serial,
                 history_count, history_count ? history[(history_count - 1) % sizeof(history)] : 0, failed);
        tud_cdc_write_str(info);
    } else if (cmd == 'E') {
        char line[100];
        int pos = snprintf(line, sizeof(line), "transition=");
        for (unsigned i = 0; i < sizeof(transition); i++)
            pos += snprintf(line + pos, sizeof(line) - pos, "%02x", transition[i]);
        pos += snprintf(line + pos, sizeof(line) - pos, " failure=");
        for (unsigned i = 0; i < failure_length; i++)
            pos += snprintf(line + pos, sizeof(line) - pos, "%02x", failure_prefix[i]);
        tud_cdc_write_str(line);
        tud_cdc_write_char('\n');
#ifndef FACTORY_BUILD
    } else if (cmd == 'G') {
        char line[48];
        snprintf(line, sizeof(line), "GPIO6..13=%02x OE=%02x\n", (gpio_get_all() >> 6) & 255,
                 (sio_hw->gpio_oe >> 6) & 255);
        tud_cdc_write_str(line);
    } else if (cmd == 'A') {
        monitor_arm();
        tud_cdc_write_str("ARMED\n");
    } else if (cmd == 'S' && armed) {
        pio_sm_set_enabled(pio1, sm, false);
        while (!pio_sm_is_rx_fifo_empty(pio1, sm) && dma_channel_is_busy(dma_chan))
            tight_loop_contents();
        dma_channel_abort(dma_chan);
        armed = false;
        remaining = dma_channel_hw_addr(dma_chan)->write_addr - (uintptr_t)samples;
        position = 0;
        char line[40];
        snprintf(line, sizeof(line), "EDGES %u\n", remaining);
        tud_cdc_write_str(line);
#endif
    }
    tud_cdc_write_flush();
}
#endif
int main(void) {
    // In a RAM image pico_unique_id returns the SDK placeholder. Read the
    // external flash RUID (0x4b, four dummy bytes) before starting USB.
#if PICO_NO_FLASH
    uint8_t cmd[13] = {0x4b}, id[13];
    rom_connect_internal_flash_fn connect = rom_func_lookup_inline(ROM_FUNC_CONNECT_INTERNAL_FLASH);
    rom_flash_exit_xip_fn leave = rom_func_lookup_inline(ROM_FUNC_FLASH_EXIT_XIP);
    rom_flash_flush_cache_fn flush = rom_func_lookup_inline(ROM_FUNC_FLASH_FLUSH_CACHE);
    rom_flash_enter_cmd_xip_fn restore = rom_func_lookup_inline(ROM_FUNC_FLASH_ENTER_CMD_XIP);
    connect();
    leave();
    hw_write_masked(&io_qspi_hw->io[1].ctrl,
                    IO_QSPI_GPIO_QSPI_SS_CTRL_OUTOVER_VALUE_LOW << IO_QSPI_GPIO_QSPI_SS_CTRL_OUTOVER_LSB,
                    IO_QSPI_GPIO_QSPI_SS_CTRL_OUTOVER_BITS);
    for (unsigned i = 0; i < sizeof(cmd); i++) {
        ssi_hw->dr0 = cmd[i];
        while (!(ssi_hw->sr & SSI_SR_RFNE_BITS))
            tight_loop_contents();
        id[i] = ssi_hw->dr0;
    }
    flush();
    restore();
    for (unsigned i = 0; i < 4; i++)
        snprintf(serial + 2 * i, 3, "%02X", id[9 + i]);
#else
    char board_id[2 * PICO_UNIQUE_BOARD_ID_SIZE_BYTES + 1];
    pico_get_unique_board_id_string(board_id, sizeof(board_id));
    memcpy(serial, board_id + strlen(board_id) - 8, 8);
#endif
#if PROBE_HAS_AL_LINK
    extern void al_gpio_init(void);
    al_gpio_init();
#endif
#ifdef FACTORY_BUILD
    activity_init();
#if PROBE_HAS_DAP && !PROBE_HAS_AL_LINK
    extern void dap_reset(void);
    dap_reset();
#endif
#endif
#if PROBE_HAS_XDS
    xds_init();
#ifndef FACTORY_BUILD
    monitor_init();
#endif
#endif
#if PROBE_UART_BRIDGE
    uart_bridge_init();
#endif
    tusb_init();
    for (;;) {
        tud_task();
#ifdef FACTORY_BUILD
        activity_tick();
#endif
#if PROBE_HAS_XDS
        bulk_task();
        console_task();
#endif
#if PROBE_UART_BRIDGE
        uart_bridge_task();
#endif
#if PROBE_HAS_XDS
        if (boot_requested) {
            tud_disconnect();
            sleep_ms(650);
            rom_reset_usb_boot_extra(-1, 0, false);
        }
#endif
    }
}
