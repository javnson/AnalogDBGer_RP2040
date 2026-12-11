// Bind an unmodified vendor driver to the selected Pico interface via SetupAPI.
#include "win_binding.h"

#define PARENT_HW "USB\\" PROFILE_HW
#define CHILD_PREFIX "USB\\" PROFILE_MI "\\"
#define VENDOR_GUID "{AE18AA60-7F6A-11D4-97DD-00010229B959}"
#define BACKEND_GUID "{D9BA0E74-AF63-49C3-A452-1BA74C74ED26}"

static int find_parent(const char *serial, DEVINST *node, char *id, int tray) {
    HDEVINFO set = SetupDiGetClassDevsA(NULL, "USB", NULL, DIGCF_PRESENT | DIGCF_ALLCLASSES);
    if (set == INVALID_HANDLE_VALUE) return failure("enumerate USB");
    SP_DEVINFO_DATA dev = {.cbSize = sizeof(dev)};
    int count = 0;
    for (DWORD i = 0; SetupDiEnumDeviceInfo(set, i, &dev); ++i) {
        char hw[2048], candidate[MAX_DEVICE_ID_LEN];
        ULONG size = sizeof(hw);
        if (CM_Get_DevNode_Registry_PropertyA(dev.DevInst, CM_DRP_HARDWAREID, NULL, hw, &size, 0) ||
            CM_Get_Device_IDA(dev.DevInst, candidate, sizeof(candidate), 0)) continue;
        if (_stricmp(hw, PARENT_HW) && !(tray && USE_BACKEND &&
            (!_stricmp(hw, "USB\\VID_0451&PID_BEF3&REV_8105") || !_stricmp(hw, "USB\\VID_0451&PID_BEF3&REV_8107") ||
             !_stricmp(hw, "USB\\VID_0451&PID_BEF3&REV_8113") || !_stricmp(hw, "USB\\VID_0451&PID_BEF3&REV_7933")))) continue;
        const char *suffix = strrchr(candidate, '\\');
        if (!suffix || strlen(suffix + 1) != 8 || strspn(suffix + 1, "0123456789abcdefABCDEF") != 8) continue;
        if (serial && _stricmp(serial, suffix + 1)) continue;
        if (!node) { puts(suffix + 1); continue; }
        strcpy(id, candidate);
        *node = dev.DevInst;
        ++count;
    }
    SetupDiDestroyDeviceInfoList(set);
    if (!node) return 0;
    if (count != 1) fprintf(stderr, "Matching Picos: %d. Expected %s in application mode. "
                            "If RPI-RP2 is mounted, leave BOOTSEL first. For multiple Picos specify a serial.\n",
                            count, PARENT_HW);
    return count == 1 ? 0 : 1;
}

static int get_child(DEVINST parent, DEVINST *child, char *id) {
    if (!CM_Get_Child(child, parent, 0)) do {
        if (!CM_Get_Device_IDA(*child, id, MAX_DEVICE_ID_LEN, 0) &&
            !_strnicmp(id, CHILD_PREFIX, strlen(CHILD_PREFIX))) return 0;
    } while (!CM_Get_Sibling(child, *child, 0));
    return 1;
}

static int al_ready(DEVINST child) {
    return service_ready(child, "ANLOCYUSB") || service_ready(child, "AnalogDBGerALLink");
}

static int backend_path(const char *id, int print_path) {
    // The legacy CyUSB driver publishes this DOS link even when it does not
    // register the custom GUID as a PnP interface. Verify the link is live.
    char path[MAX_DEVICE_ID_LEN + sizeof(BACKEND_GUID) + 8];
    snprintf(path, sizeof(path), "\\\\?\\%s#%s", id, BACKEND_GUID);
    for (char *c = path + 4; *c; ++c) if (*c == '\\') *c = '#';
    HANDLE handle = CreateFileA(path, 0, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL, OPEN_EXISTING,
                                FILE_ATTRIBUTE_NORMAL, NULL);
    if (handle == INVALID_HANDLE_VALUE) return 1;
    CloseHandle(handle);
    if (print_path) puts(path);
    return 0;
}

static int backend(DEVINST child, char *id, int query) {
    if (!al_ready(child)) {
        fprintf(stderr, "%s is not using the Anlogic driver. Run drivers\\install.bat as administrator.\n", id);
        return 1;
    }
    HKEY key;
    if (CM_Open_DevNode_Key(child, query ? KEY_READ : KEY_READ | KEY_WRITE, 0,
                            RegDisposition_OpenExisting, &key, CM_REGISTRY_HARDWARE)) return failure("open device parameters");
    char guid[64] = {0};
    DWORD size = sizeof(guid), type = 0;
    LONG rc = RegQueryValueExA(key, "DriverGUID", NULL, &type, (BYTE *)guid, &size);
    int valid = !rc && type == REG_SZ && size < sizeof(guid) &&
                (!_stricmp(guid, VENDOR_GUID) || !_stricmp(guid, BACKEND_GUID));
    int change = valid && !query && _stricmp(guid, BACKEND_GUID);
    if (change) rc = RegSetValueExA(key, "DriverGUID", 0, REG_SZ, (const BYTE *)BACKEND_GUID, sizeof(BACKEND_GUID));
    RegCloseKey(key);
    if (!valid || rc) return failure("backend DriverGUID");
    if (query) {
        if (_stricmp(guid, BACKEND_GUID)) { fputs("Run drivers\\install.bat first.\n",stderr); return 1; }
        if (backend_path(id, 1)) {
            fputs("Anlogic driver has no active backend interface. Reconnect the Pico and rerun drivers\\install.bat.\n", stderr);
            return 1;
        }
    } else if (change) {
        if (CM_Disable_DevNode(child, 0) || CM_Enable_DevNode(child, 0)) {
            fputs("Unplug/reconnect the Pico and rerun the installer.\n", stderr);
            return 1;
        }
    }
    if (!query) {
        for (int i = 0; i < 40; ++i) {
            if (!backend_path(id, 0)) return 0;
            Sleep(100);
        }
        fputs("Installed driver has no active backend interface. Reconnect the Pico and rerun drivers\\install.bat.\n", stderr);
        return 1;
    }
    return 0;
}

int main(int argc, char **argv) {
    int tray_query = argc == 3 && USE_BACKEND && !strcmp(argv[1], "--tray-path");
    int query = tray_query || (argc == 3 && !_stricmp(argv[1], "--path"));
    if (argc == 2 && USE_BACKEND && !strcmp(argv[1], "--list")) return find_parent(NULL, NULL, NULL, 1);
    if (argc == 2 && !strcmp(argv[1], "--help")) {
        puts("bind-al.exe --install [PicoSerial] | --path PicoSerial");
        if (USE_BACKEND) puts("bind-al.exe --list | --tray-path PicoSerial");
        return 0;
    }
    if (argc < 2 || argc > 3 || (!query && strcmp(argv[1], "--install"))) return 1;
    DEVINST parent, child;
    char id[MAX_DEVICE_ID_LEN], parent_id[MAX_DEVICE_ID_LEN];
    if (find_parent(argc == 3 ? argv[2] : NULL, &parent, parent_id, tray_query)) return 1;
    if (query) return get_child(parent, &child, id) || backend(child, id, 1);
    // BAT runs in the drivers directory. Use wide paths for non-ASCII user folders.
    WCHAR source[MAX_PATH], staged[MAX_PATH], *filename = NULL;
    char published[MAX_PATH], usb[MAX_PATH];
    DWORD len = GetFullPathNameW(L"anlogic\\anlocyusb.inf", MAX_PATH, source, NULL);
    if (!len || len >= MAX_PATH || !SetupCopyOEMInfW(source, NULL, SPOST_PATH, 0, staged,
                                                     MAX_PATH, NULL, &filename)) return failure("stage signed Anlogic INF");
    len = GetWindowsDirectoryA(usb, MAX_PATH);
    if (!len || !filename || len >= MAX_PATH ||
        snprintf(published, sizeof(published), "%s\\INF\\%ls", usb, filename) >= MAX_PATH) return 1;
    if (!service_ready(parent, "usbccgp")) {
        len = GetWindowsDirectoryA(usb, MAX_PATH);
        if (!len || len + sizeof("\\INF\\usb.inf") > MAX_PATH) return 1;
        strcat(usb, "\\INF\\usb.inf");
        int rc = bind_device(parent_id, usb, "USB\\COMPOSITE", "Microsoft", SPDIT_COMPATDRIVER, 1);
        if (rc) return rc;
    }
    for (int i = 0; i < 40; ++i) {
        if (!CM_Locate_DevNodeA(&parent, parent_id, 0) && !get_child(parent, &child, id)) {
            if (!al_ready(child)) {
                int rc = bind_device(id, published, "USB\\VID_336C&PID_1001", "Anlogic", SPDIT_CLASSDRIVER, 1);
                if (rc) return rc;
                if (CM_Locate_DevNodeA(&child, id, 0)) return failure("locate bound interface");
            }
            if (!USE_BACKEND) return 0;
            if (backend(child, id, 0)) return 1;
            static const WCHAR name[] = L"PICO AL-Link";
            CONFIGRET cr = CM_Set_DevNode_Registry_PropertyW(child, CM_DRP_FRIENDLYNAME,
                                                             name, sizeof(name), 0);
            if (cr != CR_SUCCESS) {
                fprintf(stderr, "Set physical AL-Link friendly name: CONFIGRET 0x%08lx\n", cr);
                return 1;
            }
            return 0;
        }
        Sleep(250);
    }
    fputs("Expected AL-Link child missing. Reconnect the Pico and rerun.\n", stderr);
    return 1;
}

