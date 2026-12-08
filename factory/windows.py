"""Generate revision-scoped Windows x64 packages for the actual USB layout."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def locate(name, env, patterns):
    candidates = [os.environ.get(env), shutil.which(name)]
    for base, pattern in patterns:
        candidates.extend(sorted(base.glob(pattern), reverse=True))
    for value in candidates:
        if value and Path(value).is_file():
            return str(Path(value).resolve())
    raise ValueError(f"找不到 {name}。请通过 {env} 指定文件路径。")


def inf(folder, name, cls, guid, models, body):
    text = f"""[Version]
Signature="$WINDOWS NT$"
Class={cls}
ClassGuid={{{guid}}}
Provider=%Provider%
CatalogFile={name}.cat
DriverVer=12/08/2026,1.0.0.0
PnpLockdown=1

[Manufacturer]
%Provider%=Models,NTamd64.10.0...16299

[Models.NTamd64.10.0...16299]
"""
    strings = ['Provider="AnalogDBGer"']
    for i, (title, section, hwid) in enumerate(models):
        text += f"%Name{i}%={section},{hwid}\n"
        strings.append(f'Name{i}="{title}"')
    (folder / (name + ".inf")).write_text(text + "\n" + body + "\n[Strings]\n" + "\n".join(strings) + "\n",
                                          encoding="ascii", newline="\r\n")


def inbox(folder, name, cls, guid, models, base, section, suffixes):
    body = "\n".join(f"[Bind.NT{s}]\nInclude={base}.inf\nNeeds={section}.NT{s}\n" for s in suffixes)
    inf(folder, name, cls, guid, [(title, "Bind", hwid) for title, hwid in models], body)


def package(usb, folder, run):
    folder.mkdir()
    hw = f"USB\\VID_{usb['vid']}&PID_{usb['pid']}&REV_{usb['revision']}"
    itf = usb["interfaces"]
    composite = usb["interface_count"] > 1

    def hwid(k):
        return hw + (f"&MI_{itf[k]:02X}" if composite else "")

    if composite:
        inbox(folder, "probe-parent", "USB", "36FC9E60-C465-11CF-8056-444553540000",
              [("Pico composite probe", hw)], "usb", "Composite.Dev", ("", ".Services"))
    if "dap" in itf:
        inbox(folder, "probe-dap", "HIDClass", "745A17A0-74D3-11D0-B6FE-00A0C90F57DA",
              [("Pico CMSIS-DAP", hwid("dap"))], "input", "HID_Inst", ("", ".HW", ".Services"))
    ports = [("Pico " + label, hwid(k)) for k, label in
             (("console", "diagnostics"), ("cdc", "UART")) if k in itf]
    if ports:
        inbox(folder, "probe-ports", "Ports", "4D36E978-E325-11CE-BFC1-08002BE10318",
              ports, "usbser", "UsbSerial_Install", ("", ".HW", ".Services"))
    if "al" in itf:
        source = Path(os.environ.get("ANLOGIC_SYS", Path(os.environ["SystemRoot"]) /
                                     "System32/drivers/anlocyusb.sys"))
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        if digest != "a55f820ec953e491779af40cbd916e658ab547d061e434adcdd94d8a7af7c934":
            raise ValueError("安路驱动不匹配项目已验证的 x64 1.2.3.20 版本")
        shutil.copyfile(source, folder / "anlocyusb.sys")
        # Reuse the actual CyUSB service, KMDF and registry settings from the bench-tested INF.
        template = (ROOT / "drivers/windows/pico-dual.inf").read_text()
        body = template[template.index("[ALLink.NT]"):template.index("[Strings]")]
        body = body.replace("%ServiceName%", '"AnalogDBGer AL-Link"').replace("%DiskName%", '"AnalogDBGer"')
        if "xds" in itf:
            models = [("Pico AL-Link backend", "TripleBackend", hwid("al")),
                      ("Pico AL-Link", "ALLink", r"USB\VID_336C&PID_1001&REV_7934")]
        else:
            models = [("Pico AL-Link", "ALLink", hwid("al"))]
            body = body[:body.index("[TripleBackend.NT]")] + body[body.index("[DestinationDirs]"):]
        inf(folder, "probe-al", "USB", "36FC9E60-C465-11CF-8056-444553540000", models, body)

    kit = Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)")) / "Windows Kits/10/bin"
    cat = locate("Inf2Cat.exe", "INF2CAT", [(ROOT / "build/wdk-tools", "**/x86/Inf2Cat.exe"),
                                            (kit, "*/x86/Inf2Cat.exe")])
    run([cat, f"/driver:{folder}", "/os:10_RS3_X64,10_VB_X64,10_GE_X64", "/uselocaltime"])
    for source in folder.glob("*.inf"):
        if not source.with_suffix(".cat").is_file():
            raise ValueError(f"缺少 {source.stem}.cat")
    if "xds" in itf:
        ti = Path(os.environ.get("TI_XDS110_DRIVERS",
                  "C:/ti/ccs1281/ccs/ccs_base/emulation/windows/xds110_drivers"))
        dest = folder / "ti"
        dest.mkdir()
        for name in ("xds110_debug.inf", "xds110_debug.cat", "i386", "x64"):
            if (ti / name).is_dir():
                shutil.copytree(ti / name, dest / name)
            else:
                shutil.copyfile(ti / name, dest / name)

    if "al" in itf and "xds" in itf:
        host = folder.parent / "al-loopback"
        host.mkdir()
        for name in ("al-link-loopback.py", "start-al-loopback.ps1"):
            shutil.copyfile(ROOT / "host" / name, host / name)
        gcc = locate("gcc.exe", "MINGW_GCC", [(Path("C:/msys64"), "ucrt64/bin/gcc.exe")])
        run([gcc, "-shared", "-O2", "-I" + str(ROOT / "host"),
             str(ROOT / "third_party/al_openocd/al_link_cyusb.c"), "-lsetupapi", "-o", str(host / "al-cyusb.dll")],
            env={**os.environ, "PATH": str(Path(gcc).parent) + os.pathsep + os.environ["PATH"]})
        (host / "start.ps1").write_text(
            "param([Parameter(Mandatory)][string]$Serial)\n"
            f'& "$PSScriptRoot/start-al-loopback.ps1" -Serial $Serial -Revision {usb["revision"]} '
            '-Dll "$PSScriptRoot/al-cyusb.dll"\nexit $LASTEXITCODE\n', encoding="ascii")
    (folder / "install.ps1").write_text(
        "# Run from elevated PowerShell after production catalogs are signed.\n"
        "$ErrorActionPreference = 'Stop'\n"
        "foreach ($inf in Get-ChildItem -LiteralPath $PSScriptRoot -Recurse -Filter *.inf) {\n"
        "    & pnputil /add-driver $inf.FullName /install\n"
        "    if ($LASTEXITCODE -notin 0,3010) { throw \"pnputil failed for $($inf.Name): $LASTEXITCODE\" }\n}\n",
        encoding="ascii")

