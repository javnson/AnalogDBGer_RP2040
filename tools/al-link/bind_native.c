// Select two already-staged drivers for one physical Pico by USB serial number.
// Build with native 64-bit MinGW. Run without --install for a read-only preview.
#define _WIN32_WINNT 0x0601
#include <windows.h>
#include <cfgmgr32.h>
#include <setupapi.h>
#include <newdev.h>
#include <stdio.h>
#include <string.h>
#include <ctype.h>

static int failure(const char *where) {
    fprintf(stderr, "%s: error 0x%08lx\n", where, GetLastError());
    return 1;
}

static int bind_device(const char *id, const char *inf, const char *model,
                       const char *provider, DWORD list, int install) {
    HDEVINFO set = SetupDiCreateDeviceInfoList(NULL, NULL);
    SP_DEVINFO_DATA dev = { .cbSize = sizeof(dev) };
    SP_DEVINSTALL_PARAMS_A params = { .cbSize = sizeof(params) };
    int rc = 1;
    if (set == INVALID_HANDLE_VALUE) return failure("create list");
    // Inherit the global class list so a child previously claimed by the TI
    // Ports class can select the USB-class driver from the one supplied INF.
    SP_DEVINFO_DATA *scope = list == SPDIT_CLASSDRIVER ? NULL : &dev;
    if (scope && !SetupDiOpenDeviceInfoA(set, id, NULL, 0, &dev)) {
        failure("open device"); goto done;
    }
    if (!SetupDiGetDeviceInstallParamsA(set, scope, &params)) {
        failure("get parameters"); goto done;
    }
    params.Flags |= DI_ENUMSINGLEINF;
    params.FlagsEx |= DI_FLAGSEX_ALLOWEXCLUDEDDRVS;
    if (snprintf(params.DriverPath, sizeof(params.DriverPath), "%s", inf) >= (int)sizeof(params.DriverPath)) goto done;
    if (!SetupDiSetDeviceInstallParamsA(set, scope, &params) ||
        !SetupDiBuildDriverInfoList(set, scope, list)) {
        failure("build driver list"); goto done;
    }
    if (!scope && !SetupDiOpenDeviceInfoA(set, id, NULL, DIOD_INHERIT_CLASSDRVS, &dev)) {
        failure("inherit USB driver list"); goto done;
    }
    for (DWORD i = 0;; ++i) {
        SP_DRVINFO_DATA_A driver = { .cbSize = sizeof(driver) };
        if (!SetupDiEnumDriverInfoA(set, &dev, list, i, &driver)) {
            failure("requested model missing"); break;
        }
        // HardwareID may be followed by a MULTI_SZ of further identifiers.
        union { SP_DRVINFO_DETAIL_DATA_A info; BYTE space[8192]; } detail = {0};
        detail.info.cbSize = sizeof(detail.info);
        if (!SetupDiGetDriverInfoDetailA(set, &dev, &driver, &detail.info, sizeof(detail), NULL)) {
            failure("read driver model"); break;
        }
        if (_stricmp(detail.info.HardwareID, model) || _stricmp(driver.ProviderName, provider)) continue;
        printf("%s -> %s [%s] (%s)\n", id, inf, detail.info.SectionName, provider);
        if (install) {
            BOOL reboot = FALSE;
            typedef BOOL (WINAPI *InstallFn)(HWND, HDEVINFO, PSP_DEVINFO_DATA, PSP_DRVINFO_DATA_W, DWORD, PBOOL);
            HMODULE library = LoadLibraryExW(L"newdev.dll", NULL, LOAD_LIBRARY_SEARCH_SYSTEM32);
            if (!library) { failure("load system newdev.dll"); break; }
            InstallFn apply;
            FARPROC proc = GetProcAddress(library, "DiInstallDevice");
            memcpy(&apply, &proc, sizeof(apply));
            // newdev exposes one Unicode entry point, even to ANSI SetupAPI clients.
            SP_DRVINFO_DATA_W selected = { .cbSize = sizeof(selected) };
            if (!SetupDiSetSelectedDriverA(set, &dev, &driver) ||
                !SetupDiGetSelectedDriverW(set, &dev, &selected)) { failure("select model"); break; }
            if (!apply || !apply(NULL, set, &dev, &selected, 0, &reboot)) { failure("install"); break; }
            if (reboot) { puts("Windows requests a reboot."); rc = 2; break; }
        }
        rc = 0; break;
    }
done:
    SetupDiDestroyDeviceInfoList(set);
    return rc;
}

static int service_ready(DEVINST node, const char *service) {
    char name[128];
    ULONG size = sizeof(name), status, problem;
    return CM_Get_DevNode_Registry_PropertyA(node, CM_DRP_SERVICE, NULL, name, &size, 0) == CR_SUCCESS &&
           !_stricmp(name, service) && CM_Get_DevNode_Status(&status, &problem, node, 0) == CR_SUCCESS &&
           (status & DN_STARTED);
}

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
