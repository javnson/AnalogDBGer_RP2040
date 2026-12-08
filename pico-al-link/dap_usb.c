#include <string.h>
#include "pico/stdlib.h"
#include "tusb.h"
#include "device/usbd_pvt.h"
#include "DAP_config.h"
#include "DAP.h"
#include "dap_usb.h"
#include "activity.h"

// One CMSIS-DAP packet is outstanding. Only rearm OUT after the IN completes.
static uint8_t request[DAP_PACKET_SIZE], response[DAP_PACKET_SIZE];

void dap_reset(void) {
    probe_deinit();
    DAP_Setup();
}
bool dap_receive(uint8_t port) {
    return usbd_edpt_xfer(port, DAP_OUT, request, sizeof(request));
}

// The CMSIS core expects the transport to supply a complete command which fits
// both buffers. Validate variable-length SWD commands before executing them.
static bool fits(const uint8_t *request, unsigned size) {
    if (!size || size > DAP_PACKET_SIZE) return false;
    unsigned in = 0, out = 0;
    switch (request[0]) {
    case ID_DAP_Transfer:
        if (size < 3) return false;
        in = 3;
        out = 3;
        for (unsigned i = 0; i < request[2]; ++i) {
            if (in >= size) return false;
            uint8_t flags = request[in++];
            if (!(flags & DAP_TRANSFER_RnW) || (flags & DAP_TRANSFER_MATCH_VALUE))
                in += 4;
            if ((flags & DAP_TRANSFER_RnW) && !(flags & DAP_TRANSFER_MATCH_VALUE))
                out += 4;
            if (flags & DAP_TRANSFER_TIMESTAMP) out += 4;
        }
        break;
    case ID_DAP_TransferBlock: {
        if (size < 5) return false;
        unsigned bytes = 4u * (request[2] | ((unsigned)request[3] << 8));
        in = 5;
        out = 4;
        if (request[4] & DAP_TRANSFER_RnW) out += bytes;
        else in += bytes;
        break;
    }
    case ID_DAP_SWD_Sequence:
        if (size < 2) return false;
        in = out = 2;
        for (unsigned i = 0; i < request[1]; ++i) {
            if (in >= size) return false;
            uint8_t seq = request[in++];
            unsigned bits = seq & SWD_SEQUENCE_CLK;
            unsigned bytes = bits ? (bits + 7) / 8 : 8;
            if (seq & SWD_SEQUENCE_DIN) out += bytes;
            else in += bytes;
        }
        break;
    case ID_DAP_SWJ_Sequence:
        if (size < 2) return false;
        in = 2 + (request[1] ? (request[1] + 7) / 8 : 32);
        break;
    case ID_DAP_Info:
    case ID_DAP_Connect:
    case ID_DAP_SWD_Configure: in = 2; break;
    case ID_DAP_Disconnect:
    case ID_DAP_ResetTarget: in = 1; break;
    case ID_DAP_HostStatus:
    case ID_DAP_Delay: in = 3; break;
    case ID_DAP_TransferConfigure:
    case ID_DAP_WriteABORT: in = 6; break;
    case ID_DAP_SWJ_Pins: in = 7; break;
    case ID_DAP_SWJ_Clock: in = 5; break;
    default: return false;
    }
    return in <= size && out <= sizeof(response);
}

static unsigned execute(const uint8_t *command, unsigned size, uint8_t *reply) {
    if (fits(command, size)) {
        ACTIVITY(DAP_BUSY);
        return DAP_ProcessCommand(command, reply) & 0xffffu;
    }
    reply[0] = 0xff;
    return 1;
}

bool dap_reply(uint8_t port, unsigned size) {
    unsigned n = execute(request, size, response);
    return usbd_edpt_xfer(port, DAP_IN, response, n);
}

// With DAP_PACKET_COUNT=1 the host reads this report before submitting the next.
static uint8_t hid_response[DAP_PACKET_SIZE];
void tud_hid_set_report_cb(uint8_t instance, uint8_t id, hid_report_type_t type,
                           const uint8_t *data, uint16_t size) {
    if (instance || id || type != HID_REPORT_TYPE_OUTPUT || !tud_hid_ready()) return;
    memset(hid_response, 0, sizeof(hid_response));
    execute(data, size, hid_response);
    tud_hid_report(0, hid_response, sizeof(hid_response));
}

uint16_t tud_hid_get_report_cb(uint8_t instance, uint8_t id, hid_report_type_t type,
                               uint8_t *data, uint16_t size) {
    if (instance || id || type != HID_REPORT_TYPE_INPUT) return 0;
    if (size > sizeof(hid_response)) size = sizeof(hid_response);
    memcpy(data, hid_response, size);
    return size;
}
