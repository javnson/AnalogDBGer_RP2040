"""Build the ten standard probe configurations into one GitHub Release asset."""
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile

from build import ROOT, build
from config import HEADER, NAMES

PROFILES = {
    "UART2USB": ("cdc",),
    "DAPLINK": ("dap",),
    "DAPLINK_UART": ("dap", "cdc"),
    "DAPLINK_ALLINK": ("dap", "al"),
    "DAPLINK_ALLINK_UART": ("dap", "al", "cdc"),
    "XDS110": ("xds",),
    "XDS110_UART(std)": ("xds", "cdc"),
    "XDS110_ALLINK": ("xds", "al"),
    "XDS110_ALLINK_UART": ("xds", "al", "cdc"),
    "FULL": ("dap", "xds", "al", "cdc"),
}

TARGET = {
    "al": {"tdi": "→ EG4S20NG88 TDI（25 脚）", "tdo": "← EG4S20NG88 TDO（21 脚）",
           "tck": "→ EG4S20NG88 TCK（26 脚）", "tms": "→ EG4S20NG88 TMS（22 脚）"},
    "dap": {"swclk": "→ STM32 SWCLK（H743 的 PA14）", "swdio": "↔ STM32 SWDIO（H743 的 PA13）"},
    "xds": {s: f"{'←' if s == 'tdo' else '→'} F280039C JTAG {s.upper()}" for s in ("tck", "tms", "tdi", "tdo")},
    "cdc": {"tx": "→ 目标 UART RX", "rx": "← 目标 UART TX"},
}


def instructions(name, config, usb):
    interfaces = usb["interfaces"]
    lines = [f"# {name}", "", "适用板卡为官方 Raspberry Pi Pico（RP2040）。本包启用 " +
             "、".join(NAMES[k] for k in PROFILES[name]) + "。", "",
             "## 烧录 Pico", "",
             "按住 Pico 的 BOOTSEL，用可传数据的 USB 线接入电脑，松开按键。将本目录的 "
             "`probe.uf2` 复制到 `RPI-RP2` 盘根目录。复制完成后 Pico 自动重启。",
             "", "## 安装 Windows x64 驱动", "",
             f"解压整个包，在设备管理器核对 USB 标识 `{usb['vid']}:{usb['pid']}`、修订号 `{usb['revision']}`。"]
    if "dap" in interfaces:
        lines += ["", "CMSIS-DAP 使用 Windows HID 驱动。连接后在 Keil 选择 **CMSIS-DAP Debugger → SW**。"]
    if "cdc" in interfaces:
        lines += ["", f"数据串口使用 Windows 自带的 usbser，设备管理器中查找 `MI_{interfaces['cdc']:02X}` 对应的 COM 口。"
                  "串口终端按目标波特率设置，默认 115200、8N1、无流控。"]
    lines += ["", "烧录并接入本配置的 Pico 后，在管理员命令提示符中进入本目录，运行下列批处理。"
              "它使用 Windows 自带驱动及本配置随附的原签名厂商包。", "", "```bat",
              r"drivers\install.bat", "```"]
    if "xds" in interfaces:
        lines += ["", "BAT 安装 TI 原版调试驱动。CCS 选择 XDS110、TMS320F280039C 和四线 JTAG，执行 Test Connection。"
                  "MI_00 为诊断口，MI_02 为调试接口。"]
    if "al" in interfaces:
        lines += ["", f"BAT 通过随包绑定工具为本配置 Pico 的 MI_{interfaces['al']:02X} 安装安路原签名驱动。"
                  "多块相同配置的 Pico 可以在 install.bat 后指定板卡的八位序列号。"]
    lines += ["", "遇到“主题中没有签名”时，关闭手动 INF 安装窗口并使用上面的 BAT。"
              "顶层 probe-*.inf/CAT 为可选的定制驱动包，供发布方签名后部署。"]
    if {"al", "xds"} <= interfaces.keys():
        lines += ["", "此组合使用本机 USB/IP 转发供 TD 识别独立的安路设备。安装 usbip-win2 和 64 位 Python，"
                  "将 D3346F2A 换成实际序列号，保持第一个终端运行，在第二个终端挂载后用 TD 扫描 Cable 0。",
                  "", "```bat", r"al-loopback\start.bat D3346F2A",
                  "usbip.exe attach -r 127.0.0.1 -b 1-1", "```"]
    lines += ["", "## 引脚连接", "", "各目标板独立供电，使用 3.3 V 逻辑，与 Pico 共地。箭头以 Pico 为起点。",
              "", "| 功能 / 信号 | Pico GPIO | Pico 物理脚 | 连接 |", "|---|---|---|---|",
              "| GND | GND | 3 | 接每块目标板 GND |"]
    for key in PROFILES[name]:
        feature = config["features"][key]
        for signal, pin in feature["pins"].items():
            lines.append(f"| {NAMES[key]} {signal.upper()} | GP{pin} | {HEADER[pin]} | {TARGET[key][signal]} |")
        for signal, led in feature["leds"].items():
            pin = led["pin"]
            if pin is not None:
                level = "低" if led["active_low"] else "高"
                lines.append(f"| {NAMES[key]} {signal.upper()} 灯 | GP{pin} | {HEADER.get(pin, '板载')} | "
                             f"{level}有效，外接 LED 串限流电阻 |")
    return "\n".join(lines) + "\n"


def pack():
    output = ROOT / "release" / "packs"
    output.mkdir(parents=True, exist_ok=True)
    label = "AnalogDBGer-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    with tempfile.TemporaryDirectory(dir=output) as scratch:
        batch = Path(scratch) / label
        batch.mkdir()
        for name, enabled in PROFILES.items():
            print(f"[{name}]", flush=True)
            config = json.loads(Path(__file__).with_name("pico-default.json").read_text(encoding="utf-8"))
            for key, feature in config["features"].items():
                feature["enabled"] = key in enabled
            folder = build(config, batch).rename(batch / name)
            manifest_file = folder / "manifest.json"
            manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
            # Build logs contain workstation paths. Ship only the runtime artifacts.
            (folder / "build.log").unlink()
            del manifest["sha256"]["build.log"]
            guide = folder / "README.md"
            guide.write_text(instructions(name, config, manifest["usb"]), encoding="utf-8")
            manifest["sha256"][guide.name] = hashlib.sha256(guide.read_bytes()).hexdigest()
            manifest_file.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        archive = batch / (label + ".zip")
        with ZipFile(archive, "w", ZIP_DEFLATED) as bundle:
            for name in PROFILES:
                for path in sorted((batch / name).rglob("*")):
                    if path.is_file():
                        bundle.write(path, path.relative_to(batch))
        with ZipFile(archive) as bundle:
            bad = bundle.testzip()
            if bad:
                raise ValueError(f"ZIP CRC failed for {bad}")
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        (batch / "SHA256SUMS.txt").write_text(f"{digest}  {archive.name}\n", encoding="ascii")
        return batch.rename(output / label)


if __name__ == "__main__":
    print(pack())

