#include "pico/stdlib.h"
#include "tusb.h"
#include "device/usbd_pvt.h"
#include "DAP_config.h"
#include "DAP.h"
#include "dap_usb.h"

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
static bool fits(unsigned size) {
    if (!size || size > sizeof(request)) return false;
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

bool dap_reply(uint8_t port, unsigned size) {
    unsigned n = 1;
    if (fits(size)) n = DAP_ProcessCommand(request, response) & 0xffffu;
    else response[0] = 0xff;
    return usbd_edpt_xfer(port, DAP_IN, response, n);
}
