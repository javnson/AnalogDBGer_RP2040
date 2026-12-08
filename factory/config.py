"""Pin allocation and USB layout shared by the editor, firmware and Windows packager."""

import re

# Values are official Pico header numbers. GP25 connects only to the onboard LED.
HEADER = dict(zip([*range(23), 26, 27, 28],
                  [1, 2, 4, 5, 6, 7, 9, 10, 11, 12, 14, 15, 16, 17, 19, 20,
                   21, 22, 24, 25, 26, 27, 29, 31, 32, 34]))
SIGNALS = {"al": ("tdi", "tdo", "tck", "tms"), "dap": ("swclk", "swdio"),
           "xds": ("tck", "tms", "tdi", "tdo"), "cdc": ("tx", "rx")}
NAMES = {"al": "Anlogic AL-Link", "dap": "CMSIS-DAP", "xds": "XDS110", "cdc": "USB CDC UART"}
LEDS = {"al": ("busy",), "dap": ("busy",), "xds": ("busy",), "cdc": ("tx", "rx")}


ROUTING = {"auto": "任意 GPIO（自动选择 UART / PIO）", "hardware": "硬件 UART（同一外设）",
           "adjacent": "硬件 UART（TX、RX 相邻）"}
UART_TX = ((0, 12, 16, 28), (4, 8, 20))
UART_RX = ((1, 13, 17), (5, 9, 21))


def uart_index(tx, rx):
    return next((i for i, outputs in enumerate(UART_TX) if tx in outputs and rx in UART_RX[i]), -1)


def pair_allowed(mode, tx, rx):
    if tx == rx:
        return False
    return mode == "auto" or (uart_index(tx, rx) >= 0 and (mode != "adjacent" or rx == tx + 1))


def choices(c, key, signal, led=False, first="tx"):
    """A primary selection must leave at least one free pin for its partner."""
    blocked = set(c["reserved"])
    mode = c.get("uart_routing", "auto")
    pair = key == "cdc" and not led and mode != "auto"
    for k, f in c["features"].items():
        if not f["enabled"]:
            continue
        for s, p in f["pins"].items():
            if k == key and not led and (s == signal or (pair and signal == first)):
                continue
            blocked.add(p)
        for s, spec in f["leds"].items():
            if not (k == key and led and s == signal):
                blocked.add(spec["pin"])
    free = set(HEADER) - blocked
    if led:
        return (set(HEADER) | {25}) - blocked
    if not pair:
        return free
    other = "rx" if signal == "tx" else "tx"
    partners = free if signal == first else {c["features"]["cdc"]["pins"][other]}
    return {pin for pin in free if any(pair_allowed(mode, **{signal: pin, other: partner}) for partner in partners)}


def sync_pair(c, first="tx"):
    """Keep an existing valid assignment, otherwise choose a free legal partner."""
    if not c["features"]["cdc"]["enabled"] or c.get("uart_routing", "auto") == "auto":
        return
    pins = c["features"]["cdc"]["pins"]
    for sig in (first, "rx" if first == "tx" else "tx"):
        available = sorted(choices(c, "cdc", sig, first=first))
        if available and pins[sig] not in available:
            pins[sig] = available[0]


def validate(c):
    if (not isinstance(c, dict) or set(c) - {"uart_routing", "class_usb_id"} != {"version", "reserved", "features"}
            or type(c["version"]) is not int or c["version"] != 1):
        raise ValueError("配置应包含 version=1、reserved 和 features")
    if not isinstance(c["features"], dict) or set(c["features"]) != set(SIGNALS):
        raise ValueError("功能列表应包含 al、dap、xds、cdc")
    if not isinstance(c.get("uart_routing", "auto"), str) or c.get("uart_routing", "auto") not in ROUTING:
        raise ValueError("未知的 CDC 引脚模式")
    ids = c.get("class_usb_id")
    if ids is not None and (not isinstance(ids, str) or not re.fullmatch(r"[0-9A-Fa-f]{4}:[0-9A-Fa-f]{4}", ids)
                            or any(int(x, 16) in (0, 65535) for x in ids.split(":"))):
        raise ValueError("通用 USB 标识应为空或四位十六进制 VID:PID")
    owners = {}

    def claim(pin, owner, onboard=False):
        if type(pin) is not int or (pin not in HEADER and not (onboard and pin == 25)):
            raise ValueError(f"{owner} 使用的 GP{pin} 不可用")
        if pin in owners:
            raise ValueError(f"GP{pin} 同时分配给 {owners[pin]} 和 {owner}")
        owners[pin] = owner

    if not isinstance(c["reserved"], list):
        raise ValueError("reserved 应为 GPIO 编号列表")
    for pin in c["reserved"]:
        claim(pin, "保留", True)
    for key, signals in SIGNALS.items():
        f = c["features"][key]
        if (not isinstance(f, dict) or set(f) != {"enabled", "pins", "leds"}
                or type(f["enabled"]) is not bool or not isinstance(f["pins"], dict)
                or set(f["pins"]) != set(signals) or not isinstance(f["leds"], dict)
                or set(f["leds"]) != set(LEDS[key])):
            raise ValueError(f"{key} 配置字段错误")
        for name, pin in f["pins"].items():
            if type(pin) is not int or pin not in HEADER:
                raise ValueError(f"{key}.{name} 需要排针 GPIO")
            if f["enabled"]:
                claim(pin, f"{key}.{name}")
        for name, led in f["leds"].items():
            if (not isinstance(led, dict) or set(led) != {"pin", "active_low"}
                    or type(led["active_low"]) is not bool):
                raise ValueError(f"{key}.{name} 指示灯字段错误")
            pin = led["pin"]
            if pin is not None:
                if type(pin) is not int or pin not in (*HEADER, 25):
                    raise ValueError(f"{key}.{name} 指示灯需要 GPIO 或 null")
                if f["enabled"]:
                    claim(pin, f"{key}.{name} LED", True)
    if not any(f["enabled"] for f in c["features"].values()):
        raise ValueError("至少选择一个已实现的功能")
    cdc = c["features"]["cdc"]
    if cdc["enabled"] and not pair_allowed(c.get("uart_routing", "auto"), **cdc["pins"]):
        raise ValueError("CDC 的 TX/RX 与所选 UART 引脚模式不匹配")
    return owners


def layout(c):
    validate(c)
    f = c["features"]
    enabled = {k for k in SIGNALS if f[k]["enabled"]}
    xds, al = "xds" in enabled, "al" in enabled
    vid, pid = (0x0451, 0xbef3) if xds else (0x336c, 0x1001) if al else (0x1209, 1)
    if not xds and not al and c.get("class_usb_id"):
        vid, pid = (int(x, 16) for x in c["class_usb_id"].split(":"))
    mask = sum(1 << i for i, k in enumerate(SIGNALS) if k in enabled)
    revision = "7933" if mask == 15 else f"81{mask:02d}"
    interfaces = {}
    pos = 0
    for key, count in (("console", 2), ("xds", 1), ("al", 1), ("dap", 1), ("cdc", 2)):
        if key in enabled or (key == "console" and xds):
            interfaces[key] = pos
            pos += count
    pins = f["cdc"]["pins"]
    uart = uart_index(**pins)
    return dict(vid=f"{vid:04X}", pid=f"{pid:04X}", revision=revision,
                interfaces=interfaces, interface_count=pos, uart=uart if "cdc" in enabled else None)


def generate(c, folder):
    usb = layout(c)
    itf = usb["interfaces"]
    f = c["features"]
    product = "Pico " + " ".join({"al": "AL-Link", "dap": "CMSIS-DAP", "xds": "XDS110",
                                  "cdc": "UART"}[k] for k in SIGNALS if k in itf)
    defines = {"PROBE_PRODUCT": f'"{product}"', "PROBE_USB_REV": "0x" + usb["revision"],
               "PROBE_USB_VID": "0x" + usb["vid"], "PROBE_USB_PID": "0x" + usb["pid"],
               "USB_COMPOSITE": int(usb["interface_count"] > 1), "AL_INTERFACE": itf.get("al", 0),
               "CDC_UART_INDEX": usb["uart"] if "cdc" in itf else 0}
    for k, name in zip(SIGNALS, ("PROBE_HAS_AL_LINK", "PROBE_HAS_DAP", "PROBE_HAS_XDS", "PROBE_UART_BRIDGE")):
        defines[name] = int(k in itf)
        for signal, pin in f[k]["pins"].items():
            defines[(k + "_" + signal).upper()] = pin
    pins, levels = [], []
    for key, leds in LEDS.items():
        for name in leds:
            led = f[key]["leds"][name]
            pins.append(led["pin"] if key in itf and led["pin"] is not None else -1)
            levels.append(int(not led["active_low"]))
    for key, values in (("PINS", pins), ("LEVELS", levels)):
        defines["FACTORY_LED_" + key] = "{" + ", ".join(map(str, values)) + "}"
    (folder / "factory_config.h").write_text("#pragma once\n" + "".join(
        f"#define {k} {v}\n" for k, v in defines.items()), encoding="ascii")
    flags = {k.upper(): k in itf for k in SIGNALS}
    flags["PIO_UART"] = usb["uart"] == -1
    (folder / "features.cmake").write_text("".join(
        f"set(FACTORY_{k} {int(v)})\n" for k, v in flags.items()), encoding="ascii")

    desc = []
    lengths = ["TUD_CONFIG_DESC_LEN"]
    for key, i in itf.items():
        if key in ("console", "cdc"):
            args = "4, 0x81, 16, 0x01, 0x84" if key == "console" else "8, 0x86, 8, 0x07, 0x87"
            desc.append(f"TUD_CDC_DESCRIPTOR({i}, {args}, 64)")
            lengths.append("TUD_CDC_DESC_LEN")
        elif key == "dap":
            desc.append(f"TUD_HID_INOUT_DESCRIPTOR({i}, 7, HID_ITF_PROTOCOL_NONE, "
                        "sizeof((uint8_t[]){TUD_HID_REPORT_DESC_GENERIC_INOUT(64)}), 0x05, 0x85, 64, 1)")
            lengths.append("TUD_HID_INOUT_DESC_LEN")
        elif key == "al":
            desc.append(f"9, TUSB_DESC_INTERFACE, {i}, 0, 3, TUSB_CLASS_VENDOR_SPECIFIC, 0, 0, 6")
            for ep in (0x82, 0x06, 0x08):
                desc.append(f"7, TUSB_DESC_ENDPOINT, {ep}, TUSB_XFER_BULK, 64, 0, 0")
            lengths.append("30")
        elif key == "xds":
            desc.append(f"TUD_VENDOR_DESCRIPTOR({i}, 5, 0x02, 0x83, 64)")
            lengths.append("TUD_VENDOR_DESC_LEN")
    desc.insert(0, f"TUD_CONFIG_DESCRIPTOR(1, {usb['interface_count']}, 0, {' + '.join(lengths)}, 0, 100)")
    (folder / "factory_usb.inc").write_text(",\n".join(desc) + "\n", encoding="ascii")
    return usb

