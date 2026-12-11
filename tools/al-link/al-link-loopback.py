"""Export one Pico AL-Link interface to the local usbip-win2 controller."""
import argparse
import asyncio
import ctypes as ct
import subprocess
import socket
import struct
import sys
from pathlib import Path

HEADER = struct.Struct("!HHI")
URB = struct.Struct("!5I")
DEVICE_ID = 0x10001
BUS = b"1-1"
DEVICE = bytes.fromhex("12 01 00 02 00 00 00 40 6c 33 01 10 34 79 01 02 03 01")
CONFIG = bytes.fromhex("09 02 27 00 01 01 00 80 32 09 04 00 00 03 ff 00 00 00 "
                       "07 05 82 02 40 00 00 07 05 06 02 40 00 00 07 05 08 02 40 00 00")
INFO = struct.pack("!256s32sIIIHHH6B", b"/pico/al-link", BUS, 1, 1, 2,
                   0x336c, 0x1001, 0x7934, 0, 0, 0, 1, 1, 1)


class Handle(ct.Structure):
    _fields_ = [("dev", ct.c_void_p), ("is_open", ct.c_bool), ("path", ct.c_char * 512)]


class Pico:
    def __init__(self, path, dll):
        self.lib = ct.CDLL(str(dll.resolve()))
        self.handle = Handle()
        create = ct.windll.kernel32.CreateFileW
        create.restype = ct.c_void_p
        create.argtypes = [ct.c_wchar_p, ct.c_uint32, ct.c_uint32, ct.c_void_p,
                           ct.c_uint32, ct.c_uint32, ct.c_void_p]
        dev = create(path, 0xc0000000, 3, None, 3, 0x40000080, None)
        if dev == ct.c_void_p(-1).value:
            raise OSError("Opening the physical Pico AL-Link interface failed")
        self.handle.dev = dev
        self.handle.is_open = True

    def close(self):
        self.lib.al_cyusb_close(ct.byref(self.handle))

    def bulk(self, ep, length, payload):
        data = (ct.c_ubyte * length)()
        if payload:
            ct.memmove(data, payload, len(payload))
        count = ct.c_int()
        fn = self.lib.al_cyusb_bulk_read if ep == 0x82 else self.lib.al_cyusb_bulk_write
        rc = fn(ct.byref(self.handle), ep, data, length, ct.byref(count), 2000)
        if rc or not 0 <= count.value <= length:
            return -5, 0, b""
        return 0, count.value, bytes(data[:count.value]) if ep == 0x82 else b""


def control(setup, serial):
    bm, request, value, index, length = struct.unpack("<BBHHH", setup)
    if bm == 0x80 and request == 6:
        kind, number = divmod(value, 256)
        if (kind, number) == (1, 0):
            return DEVICE[:length]
        if (kind, number) == (2, 0):
            return CONFIG[:length]
        if kind == 3:
            if number == 0:
                return bytes.fromhex("04 03 09 04")[:length]
            label = {1: "AnalogDBGer", 2: "Anlogic AL-Link", 3: serial + "-AL"}.get(number)
            if label is not None:
                raw = label.encode("utf-16-le")
                return (bytes([len(raw) + 2, 3]) + raw)[:length]
    if bm == 0x80 and request == 8:
        return b"\x01"[:length]
    if bm == 0x81 and request == 10:
        return b"\x00"[:length]
    if bm in (0x80, 0x81, 0x82) and request == 0:
        return b"\x00\x00"[:length]
    if (bm, request) in ((0, 5), (0, 9), (1, 11), (2, 1)) and length == 0:
        return b""
    return None


async def serve_urbs(reader, writer, pico, serial):
    pending = {}
    workers = set()
    locks = {ep: asyncio.Lock() for ep in (0x82, 6, 8)}
    async def submit(seq, addr, size, setup, payload):
        status, count, body = -32, 0, b""
        if addr in (0, 0x80):
            result = control(setup, serial)
            if result is not None:
                status, body = 0, result[:size]
                count = len(body)
        elif addr in locks:
            async with locks[addr]:
                if seq in pending:
                    status, count, body = await asyncio.to_thread(pico.bulk, addr, size, payload)
        if seq in pending and not writer.is_closing():
            pending.pop(seq)
            writer.write(URB.pack(3, seq, 0, 0, 0) +
                         struct.pack("!iiiii8x", status, count, 0, 0, 0) + body)
            await writer.drain()

    try:
        while True:
            raw = await reader.readexactly(48)
            cmd, seq, dev, direction, ep = URB.unpack_from(raw)
            if dev != DEVICE_ID or direction > 1:
                raise ValueError("invalid device or direction")
            if cmd == 2:
                unlink = struct.unpack_from("!I", raw, 20)[0]
                status = -104 if pending.pop(unlink, None) is not None else 0
                writer.write(URB.pack(4, seq, 0, 0, 0) + struct.pack("!i24x", status))
                await writer.drain()
                continue
            size = struct.unpack_from("!i", raw, 24)[0]
            if cmd != 1 or not 0 <= size <= 1024 * 1024 or seq in pending or len(workers) >= 128:
                raise ValueError("invalid USB/IP submission")
            payload = await reader.readexactly(size) if not direction else b""
            task = asyncio.create_task(submit(seq, ep | (direction << 7), size, raw[40:], payload))
            pending[seq] = task
            workers.add(task)
            task.add_done_callback(workers.discard)
    finally:
        pending.clear()
        if workers:
            await asyncio.gather(*workers, return_exceptions=True)


async def main(args):
    owned = asyncio.Lock()
    disconnected = asyncio.Event()
    async def client(reader, writer):
        pico = None
        try:
            writer.get_extra_info("socket").setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            version, cmd, status = HEADER.unpack(await reader.readexactly(8))
            if version != 0x111 or status:
                return
            if cmd == 0x8005:
                writer.write(HEADER.pack(version, 5, 0) + struct.pack("!I", 1) + INFO + bytes([255, 0, 0, 0]))
            elif cmd == 0x8003:
                bus = (await reader.readexactly(32)).rstrip(b"\0")
                if owned.locked() or bus != BUS:
                    writer.write(HEADER.pack(version, 3, 1))
                else:
                    async with owned:
                        try:
                            pico = Pico(args.path, args.dll)
                        except OSError:
                            writer.write(HEADER.pack(version, 3, 1))
                            raise
                        writer.write(HEADER.pack(version, 3, 0) + INFO)
                        await writer.drain()
                        await serve_urbs(reader, writer, pico, args.serial)
            await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        except (OSError, ValueError) as exc:
            print(exc, flush=True)
        finally:
            if pico:
                pico.close()
                disconnected.set()
            writer.close()
    server = await asyncio.start_server(client, "127.0.0.1", args.port)
    async with server:
        if args.tray:
            from al_link_session import run_session
            await run_session(args.serial, args.port, disconnected)
            return
        print(f"Pico {args.serial} AL-Link on 127.0.0.1:{args.port}/{BUS.decode()}", flush=True)
        await server.serve_forever()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path")
    parser.add_argument("--serial", required=True)
    parser.add_argument("--tray", action="store_true", help="attach for the lifetime of the tray application")
    parser.add_argument("--port", type=int, default=3240)
    parser.add_argument("--dll", type=Path, default=Path(__file__).resolve().parents[2] / "build/al-cyusb.dll")
    args = parser.parse_args()
    binder = Path(__file__).resolve().parents[1] / "drivers/bind-al.exe"
    try:
        if not args.path:
            args.path = subprocess.check_output([str(binder), "--tray-path" if args.tray else "--path", args.serial], text=True,
                                                creationflags=subprocess.CREATE_NO_WINDOW).strip()
        # usbip-win2 may reset TCP during detach. Windows Proactor shutdown can
        # then leave wait_closed pending even after the virtual port is gone.
        if args.tray and sys.version_info >= (3, 12):
            asyncio.run(main(args), loop_factory=asyncio.SelectorEventLoop)
        else:
            if args.tray:
                asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
            asyncio.run(main(args))
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        if getattr(exc, "winerror", None) == 10048:
            sys.exit("转发端口正在使用。请先结束旧的 start.bat 转发，再启动托盘。")
        sys.exit(str(exc))
