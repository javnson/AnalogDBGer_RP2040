"""Generate revision-scoped Windows x64 packages for the actual USB layout."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
AL_TOOLS = Path(__file__).resolve().parent / "al-link"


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


def signed_anlogic(folder, source, usb, kit, run):
    if os.environ.get("ANLOGIC_DRIVER_DIR"):
        dirs = [Path(os.environ["ANLOGIC_DRIVER_DIR"])]
    else:
        store = Path(os.environ["SystemRoot"]) / "System32/DriverStore/FileRepository"
        dirs = [source.parent, *store.glob("anlocyusb.inf_amd64_*")]
    expected = hashlib.sha256(source.read_bytes()).digest()
    vendor = next((d for d in dirs if all((d / ("anlocyusb." + ext)).is_file() for ext in ("inf", "cat", "sys"))
                   and hashlib.sha256((d / "anlocyusb.sys").read_bytes()).digest() == expected), None)
    if vendor is None:
        raise ValueError("请用 ANLOGIC_DRIVER_DIR 指定与 SYS 匹配的原签名 INF/CAT/SYS 目录")
    dest = folder / "anlogic"
    dest.mkdir()
    tool = locate("signtool.exe", "SIGNTOOL", [(kit, "*/x64/signtool.exe")])
    for ext in ("inf", "cat", "sys"):
        shutil.copyfile(vendor / ("anlocyusb." + ext), dest / ("anlocyusb." + ext))
    for member in ("anlocyusb.inf", "anlocyusb.sys"):
        run([tool, "verify", "/kp", "/c", str(dest / "anlocyusb.cat"), str(dest / member)])
    if usb["interface_count"] == 1:
        return
    gcc = locate("gcc.exe", "MINGW_GCC", [(Path("C:/msys64"), "ucrt64/bin/gcc.exe")])
    usb_id = f"VID_{usb['vid']}&PID_{usb['pid']}"
    run([gcc, "-O2", "-Wall", f'-DPROFILE_HW="{usb_id}&REV_{usb["revision"]}"',
         f'-DPROFILE_MI="{usb_id}&MI_{usb["interfaces"]["al"]:02X}"',
         f'-DUSE_BACKEND={int("xds" in usb["interfaces"])}', str(AL_TOOLS / "factory_bind.c"),
         "-lsetupapi", "-lcfgmgr32", "-ladvapi32", "-o", str(folder / "bind-al.exe")],
        env={**os.environ, "PATH": str(Path(gcc).parent) + os.pathsep + os.environ["PATH"]})


def installers(folder, usb):
    itf = usb["interfaces"]
    lines = ["@echo off", "setlocal", 'pushd "%~dp0" || exit /b 1',
             'if /i "%~1"=="--help" goto usage']
    vendor_infs = []
    if "xds" in itf:
        vendor_infs.append(r"ti\xds110_debug.inf")
    if "al" in itf and usb["interface_count"] == 1:
        vendor_infs.append(r"anlogic\anlocyusb.inf")
    for filename in vendor_infs:
        lines += [f'set "step=PnPUtil {filename}"', 'echo [%step%]',
                  f'"%SystemRoot%\\System32\\pnputil.exe" /add-driver "{filename}" /install',
                  'set "rc=%errorlevel%"', 'echo PnPUtil exit code %rc%.',
                  'if "%rc%"=="3010" goto reboot',
                  'if "%rc%"=="259" echo No device updated. A matching device may already have a driver or be absent.',
                  'if not "%rc%"=="0" if not "%rc%"=="259" goto failed']
    if "al" in itf and usb["interface_count"] > 1:
        lines += [f'set "step=bind-al.exe MI_{itf["al"]:02X}"', 'echo [%step%]',
                  '"bind-al.exe" --install %1', 'set "rc=%errorlevel%"', 'echo bind-al.exe exit code %rc%.',
                  'if "%rc%"=="2" goto reboot', 'if not "%rc%"=="0" goto failed']
    if "al" not in itf and "xds" not in itf:
        lines.append("echo Windows loads its built-in USB class drivers when you connect the flashed Pico.")
    if {"al", "xds"} <= itf.keys():
        lines.append("echo For TD, start AL-Link.exe in the package root.")
    lines += ["echo Driver setup completed.", "popd", "exit /b 0", ":usage",
              "echo install.bat [PicoSerial] - run as administrator with the flashed Pico connected.",
              "popd", "exit /b 0", ":reboot", "echo Restart Windows and run install.bat again.",
              "popd", "exit /b 3010", ":failed", "echo Failed at %step% with exit code %rc%.",
              "popd", "exit /b %rc%"]
    (folder / "install.bat").write_text("\n".join(lines) + "\n", encoding="ascii", newline="\r\n")
    (folder / "install.ps1").write_text('& "$PSScriptRoot/install.bat" @args\nexit $LASTEXITCODE\n', encoding="ascii")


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
        body = (AL_TOOLS / "anlogic-sections.inf.in").read_text(encoding="ascii")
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
    for inf_file in folder.glob("*.inf"):
        if not inf_file.with_suffix(".cat").is_file():
            raise ValueError(f"缺少 {inf_file.stem}.cat")
    if "al" in itf:
        signed_anlogic(folder, source, usb, kit, run)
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

        tool = locate("signtool.exe", "SIGNTOOL", [(kit, "*/x64/signtool.exe")])
        for member in [dest / "xds110_debug.inf", *(dest / "x64").glob("*.dll")]:
            run([tool, "verify", "/pa", "/c", str(dest / "xds110_debug.cat"), str(member)])

    if "al" in itf and "xds" in itf:
        host = folder.parent / "al-loopback"
        host.mkdir()
        for name in ("al-link-loopback.py", "al_link_session.py", "start-al-loopback.ps1"):
            shutil.copyfile(AL_TOOLS / name, host / name)
        framework = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319"
        csc = locate("csc.exe", "CSC", [(framework, "csc.exe")])
        run([csc, "/nologo", "/target:winexe", "/platform:x64", "/codepage:65001",
             "/reference:System.Windows.Forms.dll", "/reference:System.Drawing.dll",
             f"/win32icon:{AL_TOOLS / 'al-link.ico'}", f"/out:{folder.parent / 'AL-Link.exe'}",
             str(AL_TOOLS / "ALLinkTray.cs")])
        gcc = locate("gcc.exe", "MINGW_GCC", [(Path("C:/msys64"), "ucrt64/bin/gcc.exe")])
        run([gcc, "-shared", "-O2", "-I" + str(AL_TOOLS),
             str(ROOT / "third_party/al_openocd/al_link_cyusb.c"), "-lsetupapi", "-o", str(host / "al-cyusb.dll")],
            env={**os.environ, "PATH": str(Path(gcc).parent) + os.pathsep + os.environ["PATH"]})
        (host / "start.ps1").write_text(
            "param([Parameter(Mandatory)][string]$Serial)\n"
            f'& "$PSScriptRoot/start-al-loopback.ps1" -Serial $Serial -Revision {usb["revision"]} '
            '-Dll "$PSScriptRoot/al-cyusb.dll"\nexit $LASTEXITCODE\n', encoding="ascii")
        (host / "start.bat").write_text(
            '@echo off\nsetlocal\nif "%~1"=="" exit /b 1\n'
            'python "%~dp0al-link-loopback.py" --serial "%~1" --dll "%~dp0al-cyusb.dll"\n'
            'exit /b %errorlevel%\n', encoding="ascii", newline="\r\n")
    installers(folder, usb)
