"""Exercise a Pico C2000_SCAN RAM image on the F28003x four-wire chain."""
import argparse
import struct

import serial


def cdc_exchange(port, request):
    port.write(request)
    header = port.read(3)
    if len(header) != 3 or header[0] != 0x2A:
        raise ValueError(f"Missing XDS frame after {request.hex()}: {header.hex()}")
    length, = struct.unpack_from("<H", header, 1)
    return header + port.read(length)


def command(exchange, payload, expected_data, valid_mask=0xFF):
    request = b"*" + struct.pack("<H", len(payload)) + payload
    reply = exchange(request)
    print(f"OUT={request.hex()} IN={reply.hex()}")
    expected = b"*" + struct.pack("<H", len(expected_data)) + expected_data
    if (len(reply) != len(expected) or reply[:-1] != expected[:-1]
            or (reply[-1] ^ expected[-1]) & valid_mask):
        raise ValueError(f"Expected {expected.hex()} (last byte mask {valid_mask:#04x})")


def scan(bits, path, tdi):
    size = (bits + 7) // 8
    header = struct.pack("<BHBBBB6H", 0x0C, bits, path, 1, 2, 1, 0, 0, 0, 1, size, size)
    return header + tdi.to_bytes(size, "little")


def exercise(exchange, reference):
    ok = bytes(4)
    command(exchange, b"\x01", ok)
    try:
        if reference:
            command(exchange, struct.pack("<BI", 0x2B, 1), ok)
        command(exchange, struct.pack("<BII", 9, 1, 1), ok)
        command(exchange, scan(32, 3, 0x01000000), ok + struct.pack("<I", 0x0BB7902F))
        command(exchange, scan(6, 4, 0x04), ok + b"\x01", valid_mask=0x3F)
        command(exchange, scan(64, 3, 0x596AC3E1), ok + struct.pack("<II", 0x0BB7902F, 0x596AC3E1))
        command(exchange, scan(6, 4, 0x3F), ok + b"\x01", valid_mask=0x3F)
        command(exchange, scan(64, 3, 0x596AC3E1), ok + struct.pack("<Q", 0xB2D587C2))
        if not reference:
            command(exchange, bytes.fromhex("3308d005000ad00500010101010100000020"), b"\xff" * 4)
    finally:
        try:
            if reference:
                command(exchange, b"\x2c", ok)
        finally:
            command(exchange, b"\x02", ok)
    print("PASS: IDCODE, explicit IR, marker and BYPASS")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", nargs="?", help="Pico CDC port, e.g. COM8")
    parser.add_argument("--reference", metavar="SERIAL", help="run scans on a genuine XDS110 using PyUSB and libusb-package")
    args = parser.parse_args()
    if bool(args.port) == bool(args.reference):
        parser.error("select either a Pico port or an XDS110 serial number")
    if args.port:
        with serial.Serial(args.port, 115200, timeout=2, write_timeout=2) as port:
            port.write(b"?")
            if port.readline().strip() not in (b"C2000_SCAN GP14=TCK GP15=TMS GP12=TDI GP13=TDO",
                                               b"C2000_SCAN GP10=TCK GP11=TMS GP12=TDI GP13=TDO"):
                raise RuntimeError("Unexpected diagnostic firmware")
            port.write(b"x")
            exercise(lambda request: cdc_exchange(port, request), False)
        return

    import libusb_package
    import usb.util
    probes = libusb_package.find(find_all=True, idVendor=0x0451, idProduct=0xBEF3)
    probe = next((dev for dev in probes if dev.serial_number == args.reference), None)
    if probe is None:
        raise RuntimeError("Reference XDS110 not found")

    def bulk_exchange(request):
        probe.write(0x02, request, timeout=2000)
        return bytes(probe.read(0x83, 512, timeout=2000))

    usb.util.claim_interface(probe, 2)
    try:
        exercise(bulk_exchange, True)
    finally:
        usb.util.release_interface(probe, 2)
        usb.util.dispose_resources(probe)


if __name__ == "__main__":
    main()
