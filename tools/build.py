"""Build and verify one Pico factory configuration from the command line."""
import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

from config import HEADER, NAMES, generate, layout, validate
from windows import ROOT, package


def verify_uf2(file, usb):
    data = file.read_bytes()
    blocks = {}
    for offset in range(0, len(data), 512):
        block = data[offset:offset + 512]
        m1, m2, flags, addr, size, number, total, family = struct.unpack_from("<8I", block)
        if ((m1, m2, flags & 0x2000, size, family) != (0x0a324655, 0x9e5d5157, 0x2000, 256, 0xe48bff56)
                or struct.unpack_from("<I", block, 508)[0] != 0x0ab16f30 or addr in blocks
                or total * 512 != len(data) or number != offset // 512):
            raise ValueError("UF2 数据块错误")
        blocks[addr] = block[32:32 + size]
    addresses = sorted(blocks)
    if not addresses or addresses != list(range(0x10000000, 0x10000000 + len(blocks)*256, 256)):
        raise ValueError("UF2 Flash 地址范围错误")
    rom = b"".join(blocks[a] for a in addresses)
    identity = struct.pack("<HHH", *(int(usb[k], 16) for k in ("vid", "pid", "revision")))
    if bytes([18, 1, 0, 2, *( (239, 2, 1) if usb["interface_count"] > 1 else (0, 0, 0)), 64]) + identity not in rom:
        raise ValueError("镜像中的 USB 设备标识与驱动配置不符")
    funcs = usb["interfaces"]
    expected = {}
    iads = {}
    for k, i in funcs.items():
        if k in ("console", "cdc"):
            eps = (0x81, 0x01, 0x84) if k == "console" else (0x86, 0x07, 0x87)
            expected[i] = (2, {eps[0]})
            expected[i + 1] = (10, set(eps[1:]))
            iads[i] = 2
        else:
            expected[i] = {"al": (255, {0x82, 6, 8}), "dap": (3, {5, 0x85}), "xds": (255, {2, 0x83})}[k]
    start = 0
    while (start := rom.find(b"\x09\x02", start)) >= 0:
        n = int.from_bytes(rom[start + 2:start + 4], "little")
        if 9 < n < 512 and rom[start + 4:start + 9] == bytes((len(expected), 1, 0, 128, 50)):
            interfaces, groups = {}, {}
            pos = start + 9
            while pos + 2 <= start + n:
                size, kind = rom[pos:pos+2]
                if size < 2 or pos + size > start + n: break
                d = rom[pos:pos + size]
                if kind == 4 and size == 9:
                    idx = d[2]
                    interfaces[idx] = (d[5], set())
                elif kind == 5 and size == 7 and interfaces:
                    interfaces[idx][1].add(d[2])
                elif kind == 11 and size == 8:
                    groups[d[2]] = d[3]
                pos += size
            if pos == start + n and interfaces == expected and groups == iads:
                return
        start += 2
    raise ValueError("UF2 中的配置描述符、IAD 或端点与量产配置不符")


def sdk_args():
    base = Path.home() / ".pico-sdk"
    defaults = {"PICO_SDK_PATH": base / "sdk/2.2.0",
                "PICO_TOOLCHAIN_PATH": base / "toolchain/14_2_Rel1",
                "picotool_DIR": base / "picotool/2.2.0-a4/picotool",
                "pioasm_DIR": base / "tools/2.2.0/pioasm"}
    return [f"-D{k}={Path(os.environ.get(k, v)).as_posix()}" for k, v in defaults.items()]


def build(c, output):
    owners = validate(c)
    scratch = ROOT / "build/factory"
    scratch.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=scratch) as work, tempfile.TemporaryDirectory(dir=output) as stage:
        work, staging = Path(work), Path(stage)
        release = staging / "deliverables"
        release.mkdir()
        usb = generate(c, work)
        tag = "-".join(k for k in NAMES if k in usb["interfaces"])
        dest = output / ("pico-" + tag + "-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
        with (work / "build.log").open("w", encoding="utf-8") as log:
            def run(cmd, env=None):
                log.write(subprocess.list2cmdline(cmd) + "\n")
                log.flush()
                p = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, env=env)
                if p.returncode:
                    log.flush()
                    tail = (work / "build.log").read_text(encoding="utf-8", errors="replace")[-4500:]
                    raise RuntimeError(tail)
            print("正在编译固件……", flush=True)
            run(["cmake", "-S", str(ROOT / "src"), "-B", str(work / "bin"), "-G", "Ninja",
                 "-DPROBE_PROFILE=FACTORY", "-DPICO_BOARD=pico", f"-DFACTORY_CONFIG_DIR={work.as_posix()}", *sdk_args()])
            run(["cmake", "--build", str(work / "bin"), "--parallel", "8"])
            image = release / "probe.uf2"
            shutil.copyfile(work / "bin/probe_factory.uf2", image)
            verify_uf2(image, usb)
            print("固件描述符已核对，正在生成 Windows x64 驱动包……", flush=True)
            package(usb, release / "drivers", run)
        shutil.copyfile(work / "build.log", release / "build.log")
        (release / "config.json").write_text(json.dumps(c, indent=2) + "\n", encoding="utf-8")
        wiring = ["GPIO  物理脚  信号"]
        for pin, owner in sorted(owners.items()):
            label = owner
            if owner.endswith(" LED"):
                k, s = owner.split()[0].split(".")
                low = c["features"][k]["leds"][s]["active_low"]
                label += " 低有效" if low else " 高有效"
            wiring.append(f"GP{pin:02d}  {str(HEADER.get(pin, '板载')):>3}  {label}")
        (release / "pinout.txt").write_text("\n".join(wiring) + "\n", encoding="utf-8-sig")
        manifest = dict(board="Raspberry Pi Pico RP2040", usb=usb, gpio=owners,
                        catalogs="Default installer uses Windows and signed vendor drivers; optional custom catalogs are unsigned",
                        sha256={p.relative_to(release).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                                for p in sorted(release.rglob("*")) if p.is_file()})
        (release / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
                                               encoding="utf-8")
        release.rename(dest)
    return dest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / "release/factory")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    c = json.loads(args.config.read_text(encoding="utf-8-sig"))
    if args.check:
        print(json.dumps(layout(c), indent=2))
    else:
        print(build(c, args.output.resolve()), flush=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError) as exc:
        sys.exit(str(exc))

