"""Compare two serial-selected dbgjtag sessions in a Windows USBPcap capture."""
import argparse
import csv
import shutil
import subprocess
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path


def transactions(rows, address):
    buffers = {2: bytearray(), 0x83: bytearray()}
    requests = []
    waiting = None
    for line in rows:
        frame, device, endpoint, payload = line.split("\t")
        ep = int(endpoint, 16)
        if int(device) != address or ep not in buffers:
            continue
        buffer = buffers[ep]
        buffer.extend(bytes.fromhex(payload))
        while len(buffer) >= 3:
            if buffer[0] != 0x2a:
                raise ValueError(f"Frame {frame}: invalid XDS110 header")
            size = 3 + int.from_bytes(buffer[1:3], "little")
            if len(buffer) < size:
                break
            packet = bytes(buffer[3:size])
            del buffer[:size]
            if ep == 2:
                if waiting is not None or not packet:
                    raise ValueError(f"Frame {frame}: overlapping or empty request")
                waiting = frame, packet
            else:
                if waiting is None or len(packet) < 4:
                    raise ValueError(f"Frame {frame}: unexpected or short reply")
                requests.append((*waiting, frame, packet))
                waiting = None
    if waiting or any(buffers.values()) or not requests:
        raise ValueError(f"Incomplete or empty capture for device {address}")
    return requests


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--reference", required=True, type=int, help="reference USB address")
    parser.add_argument("--pico", required=True, type=int, help="Pico USB address")
    parser.add_argument("--tshark", default=shutil.which("tshark") or "C:/Program Files/Wireshark/tshark.exe")
    args = parser.parse_args()
    rows = subprocess.check_output([args.tshark, "-r", str(args.capture), "-Y",
        "usb.capdata && (usb.endpoint_address==0x02 || usb.endpoint_address==0x83)",
        "-T", "fields", "-e", "frame.number", "-e", "usb.device_address", "-e",
        "usb.endpoint_address", "-e", "usb.capdata"], text=True).splitlines()
    ref, pico = (transactions(rows, a) for a in (args.reference, args.pico))
    match = SequenceMatcher(None, [r[1] for r in ref], [p[1] for p in pico], autojunk=False)
    totals = Counter()

    def fields(item):
        return (item[0], item[2], item[1].hex(), item[3].hex()) if item else ("",) * 4

    with args.output.open("w", encoding="utf8", newline="") as output:
        writer = csv.writer(output)
        names = ("request_frame", "reply_end_frame", "request_hex", "reply_hex")
        writer.writerow(["comparison", *("reference_" + n for n in names), *("pico_" + n for n in names)])
        for tag, a, b, c, d in match.get_opcodes():
            pairs = zip(ref[a:b], pico[c:d]) if tag == "equal" else (
                [(r, None) for r in ref[a:b]] + [(None, p) for p in pico[c:d]])
            for r, p in pairs:
                if r and p:
                    label = "identical" if r[3] == p[3] else "reply differs"
                else:
                    label = "reference only" if r else "Pico only"
                writer.writerow([label, *fields(r), *fields(p)])
                totals[label] += 1
    print(f"{len(ref)} reference transactions, {len(pico)} Pico transactions")
    print(dict(totals))


if __name__ == "__main__":
    main()
