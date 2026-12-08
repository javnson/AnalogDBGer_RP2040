// SPDX-License-Identifier: GPL-2.0-or-later
#include "../third_party/al_openocd/al_link_cyusb.h"
#include <stdlib.h>
#include <string.h>

typedef struct {
    al_cyusb_handle_t usb;
    HANDLE dap_lock;
} probe_t;

__declspec(dllexport) void dap_close(probe_t *p) {
    if (!p) return;
    if (p->usb.is_open) al_cyusb_close(&p->usb);
    if (p->dap_lock) CloseHandle(p->dap_lock);
    free(p);
}

// A lifetime-owned named event prevents two DAP clients from crossing replies.
// TD uses separate endpoints and does not acquire this lock.
__declspec(dllexport) probe_t *dap_open(void) {
    probe_t *p = calloc(1, sizeof(*p));
    if (!p) return NULL;
    p->dap_lock = CreateEventA(NULL, TRUE, FALSE, "Local\\PicoDualCmsisDap");
    if (!p->dap_lock || GetLastError() == ERROR_ALREADY_EXISTS) {
        dap_close(p);
        return NULL;
    }
    const uint16_t vids[] = {0x336c, 0}, pids[] = {0x1001, 0};
    if (al_cyusb_open(vids, pids, &p->usb)) {
        dap_close(p);
        return NULL;
    }
    return p;
}

__declspec(dllexport) int dap_exchange(probe_t *p, const uint8_t *cmd, int size, uint8_t *reply) {
    int bytes = 0;
    if (!p || size < 1 || size > 64) return -1;
    if (al_cyusb_bulk_write(&p->usb, 0x01, cmd, size, &bytes, 3000) || bytes != size) return -1;
    if (al_cyusb_bulk_read(&p->usb, 0x81, reply, 64, &bytes, 5000) || bytes < 1) return -1;
    return bytes;
}
