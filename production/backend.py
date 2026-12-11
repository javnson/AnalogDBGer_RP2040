"""Physical Pico RPC and installation policy."""
import asyncio
import configparser
import re
import struct
from pathlib import Path

import serial
from serial.tools import list_ports

FEATURES = ("al_link", "cmsis_dap", "xds110", "cdc_uart", "ice40", "xilinx_xvc")
HEADER = struct.Struct("<2sBBH")

class Probe:
    def __init__(self, port):
        self.io = serial.Serial(port.device, 115200, timeout=3, write_timeout=3)
        self.serial = port.serial_number
        self.lock = asyncio.Lock()
        self.dead = False

    def transact(self, channel, op, data=b""):
        if len(data) > 4104:
            raise ValueError("Packet too large")
        if self.dead:
            raise OSError("Physical transport is offline")
        try:
            self.io.write(HEADER.pack(b"PB", channel, op, len(data)) + data)
            head = self.io.read(6)
            if len(head) != 6:
                raise OSError("Pico response timed out")
            magic, source, status, count = HEADER.unpack(head)
            if magic != b"PB" or source != channel or count > 4104:
                raise OSError("Invalid Pico response header")
            reply = self.io.read(count)
            if len(reply) != count:
                raise OSError("Incomplete Pico response")
        except OSError:
            self.dead = True
            raise
        if status:
            reasons = {255:"Invalid operation or arguments",254:"Function disabled",
                       253:"Function not ready",252:"CDONE did not confirm configuration",251:"Expected W25Q32JV EF 40 16",
                       250:"SPI NOR write-enable or busy timeout",249:"SPI NOR readback mismatch"}
            raise ValueError(reasons.get(status, f"Pico status {status}"))
        return reply

    async def call(self, channel, op, data=b""):
        async with self.lock:
            # A cancelled USB/IP read must not let another thread enter the serial port.
            task = asyncio.create_task(asyncio.to_thread(self.transact, channel, op, data))
            try:
                return await asyncio.shield(task)
            except asyncio.CancelledError:
                try:
                    await task
                finally:
                    raise

def validate(names):
    if not isinstance(names, (list,tuple)) or any(k not in FEATURES for k in names) or len(set(names))!=len(names):
        raise ValueError("Invalid or duplicate feature")
    return [k for k in FEATURES if k in names]

def policy(path):
    ini = configparser.ConfigParser(interpolation=None)
    with Path(path).open(encoding="utf-8-sig") as fp:
        ini.read_file(fp)
    if ini["package"]["schema_version"]!="1" or not ini["package"]["product_version"].strip():
        raise ValueError(f"Invalid package version in {path}")
    prod = ini["product"]
    mode = prod["mode"]
    vid,pid = (int(prod[k],16) for k in ("vid","pid"))
    if mode not in ("production","professional") or not (0<vid<65536 and 0<pid<65536):
        raise ValueError(f"Invalid USB identity in {path}")
    serial_id=prod.get("serial","").upper().strip()
    if serial_id and not re.fullmatch("[0-9A-F]{16}",serial_id):
        raise ValueError("Expected a full 16-digit board serial")
    names = validate([k.strip() for k in ini["mapping"]["enabled"].split(",") if k.strip()])
    return (vid,pid),dict(mode=mode, serial=serial_id, name=prod["name"], enabled=names,
                          version=ini["package"]["product_version"])

def connected(rules):
    for p in list_ports.comports():
        rule=rules.get((p.vid,p.pid))
        if rule and re.fullmatch("[0-9a-fA-F]{16}",p.serial_number or "") and (
                not rule["serial"] or rule["serial"]==p.serial_number.upper()):
            yield p,rule
