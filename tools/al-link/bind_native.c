// Select two already-staged drivers for one physical Pico by USB serial number.
// Build with native 64-bit MinGW. Run without --install for a read-only preview.
#include "win_binding.h"

int main(int argc, char **argv) {
    if (argc < 3 || argc > 4 || (strlen(argv[1]) != 16 && strlen(argv[1]) != 8) ||
        (argc == 4 && strcmp(argv[3], "--install"))) return 1;
    for (const char *p = argv[1]; *p; ++p) if (!isxdigit((unsigned char)*p)) return 1;
    // The Windows-assigned published name can change when the TD driver is installed again.
    unsigned index;
    char canonical[32];
    if (sscanf(argv[2], "oem%u.inf", &index) != 1) return 1;
    snprintf(canonical, sizeof(canonical), "oem%u.inf", index);
    if (strcmp(canonical, argv[2])) return 1;
    char parent[MAX_DEVICE_ID_LEN], id[MAX_DEVICE_ID_LEN], windows[MAX_PATH];
    char usb[MAX_PATH + 40], anlogic[MAX_PATH + 40];
    UINT length = GetWindowsDirectoryA(windows, sizeof(windows));
    if (!length || length >= sizeof(windows)) return failure("Windows directory");
    snprintf(usb, sizeof(usb), "%s\\INF\\usb.inf", windows);
    snprintf(anlogic, sizeof(anlogic), "%s\\INF\\%s", windows, canonical);
    const int triple = strlen(argv[1]) == 8;
    snprintf(parent, sizeof(parent), triple ? "USB\\VID_0451&PID_BEF3\\%s" : "USB\\VID_336C&PID_1001\\%s", argv[1]);
    DEVINST node;
    int install = argc == 4;
    if (CM_Locate_DevNodeA(&node, parent, 0) != CR_SUCCESS) { puts("Pico not present"); return 1; }
    if (triple) {
        char ids[2048] = {0};
        ULONG bytes = sizeof(ids);
        if (CM_Get_DevNode_Registry_PropertyA(node, CM_DRP_HARDWAREID, NULL, ids, &bytes, 0) != CR_SUCCESS ||
            _stricmp(ids, "USB\\VID_0451&PID_BEF3&REV_7933")) {
            puts("Expected Pico triple revision 7933"); return 1;
        }
    }
    if (!service_ready(node, "usbccgp")) {
        int rc = bind_device(parent, usb, "USB\\COMPOSITE", "Microsoft", SPDIT_COMPATDRIVER, install);
        if (rc || !install) return rc;
    }
    const char *prefix = triple ? "USB\\VID_0451&PID_BEF3&MI_03\\" : "USB\\VID_336C&PID_1001&MI_00\\";
    for (int retry = 0; retry < (install ? 40 : 1); ++retry) {
        DEVINST child;
        if (CM_Locate_DevNodeA(&node, parent, 0) == CR_SUCCESS &&
            CM_Get_Child(&child, node, 0) == CR_SUCCESS) do {
            if (CM_Get_Device_IDA(child, id, sizeof(id), 0) != CR_SUCCESS ||
                _strnicmp(id, prefix, strlen(prefix))) continue;
            if (service_ready(child, "ANLOCYUSB") || service_ready(child, "AnalogDBGerALLink")) {
                puts("AL-Link child started"); return 0;
            }
            return bind_device(id, anlogic, "USB\\VID_336C&PID_1001", "Anlogic", SPDIT_CLASSDRIVER, install);
        } while (CM_Get_Sibling(&child, child, 0) == CR_SUCCESS);
        if (install) Sleep(250);
    }
    puts("AL-Link child missing"); return 1;
}
