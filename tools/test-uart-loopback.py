"""Physical GP0–GP1 loopback regression on the TRIPLE Pico's Windows data COM port."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from random import Random
from time import monotonic

import serial
from serial.tools import list_ports


def check(port, baud, bits, parity, stops, size):
    # Different data in every USB packet catches losses, duplication and reordering.
    rng = Random(baud + bits + size)
    mask = (1 << bits) - 1
    data = bytes(i & mask for i in range(256)) + bytes(rng.randrange(mask + 1) for _ in range(size - 256))
    timeout = size * (bits + stops + 2) / baud + 5
    with serial.Serial(port, baud, bytesize=bits, parity=parity, stopbits=stops,
                       timeout=0.2, write_timeout=timeout) as stream:
        stream.reset_input_buffer()
        with ThreadPoolExecutor(max_workers=1) as pool:
            written = pool.submit(stream.write, data)
            received = bytearray()
            end = monotonic() + timeout
            while len(received) < size and monotonic() < end:
                received.extend(stream.read(min(4096, size - len(received))))
            if written.result() != size or received != data:
                offset = next((i for i, (a, b) in enumerate(zip(data, received)) if a != b), len(received))
                raise RuntimeError(f"{port} {baud}: received {len(received)}/{size}, first mismatch at {offset}")
    print(f"PASS {port} {baud} {bits}{parity}{stops} {size} bytes", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial", required=True, help="Pico USB serial (eight hex digits)")
    args = parser.parse_args()
    # MI_00 has the same VID/PID and a byte-command console. Only send test data to MI_05.
    ports = [p.device for p in list_ports.comports()
             if (p.vid, p.pid, p.serial_number) == (0x0451, 0xbef3, args.serial.upper())
             and (p.location or "").partition(":")[2].endswith(".5")]
    if len(ports) != 1:
        raise SystemExit(f"Expected one CDC UART interface MI_05, found {ports}")
    for settings in [(1200, 8, "N", 1, 256), (9600, 7, "E", 1, 1024),
                     (57600, 8, "O", 2, 4096), (115200, 8, "N", 1, 65536),
                     (921600, 8, "N", 1, 131072)]:
        check(ports[0], *settings)


if __name__ == "__main__":
    main()
