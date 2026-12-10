"""Manage the USB/IP attachment owned by a single tray session."""
import asyncio
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading


def imported_port(listing, uri):
    sections = re.split(r"(?im)^\s*Port\s+(\d+):", listing)
    for number, details in zip(sections[1::2], sections[2::2]):
        if "(336c:1001)" in details.lower() and uri in details.split():
            return int(number)
    return None


async def run_session(serial, port, disconnected):
    if port != 3240:
        raise ValueError("The tray uses the default USB/IP port 3240")
    exe = Path(os.environ["ProgramFiles"]) / "USBip/usbip.exe"
    if not exe.is_file():
        exe = shutil.which("usbip.exe")
    if not exe:
        raise RuntimeError("找不到 usbip.exe。请先安装 usbip-win2 x64 客户端和虚拟控制器驱动。")
    uri = "usbip://127.0.0.1:3240/1-1"

    async def usbip(*args):
        proc = await asyncio.create_subprocess_exec(
            str(exe), *args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            output, _ = await asyncio.wait_for(proc.communicate(), 20)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            raise RuntimeError(f"usbip {args[0]} 超时")
        detail = output.decode(errors="replace").strip()
        if proc.returncode:
            raise RuntimeError(f"usbip {args[0]} 返回 {proc.returncode}\n{detail}")
        return detail

    previous = imported_port(await usbip("port"), uri)
    if previous is not None:
        raise RuntimeError(f"已有手动挂载的端口 {previous}。请退出 TD，执行 usbip.exe detach -p {previous} 后重试。")

    # A closed pipe also covers an unexpected exit of the tray process.
    loop = asyncio.get_running_loop()
    def wait_for_tray():
        os.read(sys.stdin.fileno(), 1)
        if not loop.is_closed():
            loop.call_soon_threadsafe(disconnected.set)
    threading.Thread(target=wait_for_tray, daemon=True).start()
    try:
        await usbip("attach", "-r", "127.0.0.1", "-b", "1-1")
        number = imported_port(await usbip("port"), uri)
        if number is None:
            raise RuntimeError("USB/IP 未列出本机的虚拟 AL-Link。请检查 usbip.exe port 的输出。")
        print(f"READY {serial} {number}", flush=True)
        await disconnected.wait()
    finally:
        # Port numbers can be reused after external removal. Check the URI and
        # VID/PID again before detaching while we still own the TCP listener.
        number = imported_port(await usbip("port"), uri)
        if number is not None:
            await usbip("detach", "-p", str(number))
