"""Regenerate the repository XDS110 command and operation indexes with TShark."""
import argparse
import csv
import shutil
import struct
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

ANALYSIS = Path(__file__).resolve().parents[1]
CAPTURES = {
    "openocd": "xds110-reference-hs",
    "ccs12-read": "xds110-ccs1281",
    "ccs21-read": "xds110-ccs21",
    "ccs12-operations": "xds110-ccs1281-operations",
    "ccs12-coverage": "xds110-ccs1281-coverage",
    "matched": "xds110-reference-matched-scans",
}
MARKER = bytes.fromhex("2a12003308d005000ad00500010101010100000020")
MARKER_REPLY = bytes.fromhex("2a08000000000080250700")


def read_capture(tshark, path, address):
    out_ep = f"{address}.2"
    in_ep = f"{address}.3"
    result = subprocess.check_output([
        tshark, "-r", str(path), "-Y", f'usbll.data && (usbll.addr=="{out_ep}" || usbll.addr=="{in_ep}")',
        "-T", "fields", "-e", "frame.number", "-e", "usbll.addr", "-e", "usbll.data",
    ], text=True)
    packets = []
    for line in result.splitlines():
        number, route, hex_data = line.split("\t")
        data = bytes.fromhex(hex_data)
        if len(data) < 4 or data[0] != 0x2A or len(data) != 3 + int.from_bytes(data[1:3], "little"):
            raise ValueError(f"{path.name} frame {number}: expected a complete XDS message")
        packets.append((int(number), route == f"host,{out_ep}", data))
    if not packets:
        raise ValueError(f"No XDS packets in {path} at USB address {address}")
    return packets


def write_csv(path, header, rows):
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(header)
        writer.writerows(rows)


def phase_rows(captures, stem, packets):
    labels = [line.split(" MARK ")[1] for line in (captures / (stem + ".txt")).read_text().splitlines()
              if " MARK " in line]
    indexes = [i for i, (_, is_out, data) in enumerate(packets) if is_out and data == MARKER]
    if len(indexes) != len(labels) or not indexes:
        raise ValueError(f"Expected {len(labels)} markers in {stem}, found {len(indexes)}")
    for i, (label, start) in enumerate(zip(labels, indexes)):
        end = indexes[i + 1] if i + 1 < len(indexes) else len(packets)
        if packets[start + 1][1:] != (False, MARKER_REPLY):
            raise ValueError(f"Missing marker response after frame {packets[start][0]}")
        window = packets[start + 2:end]
        counts = Counter(data[3] for _, is_out, data in window if is_out)
        yield [stem, label, packets[start][0], packets[start + 1][0], window[0][0],
               window[-1][0], sum(counts.values()),
               " ".join(f"{op:02X}={n}" for op, n in sorted(counts.items()))]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tshark", default=shutil.which("tshark") or r"C:\Program Files\Wireshark\tshark.exe")
    parser.add_argument("--address", type=int, default=49, help="USB address in the archived captures")
    parser.add_argument("--captures", type=Path, default=ANALYSIS / "captures", help="Directory with PCAPNG captures and matching text files")
    parser.add_argument("--output", type=Path, default=ANALYSIS)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    commands = defaultdict(Counter)
    first = {}
    phases = []
    scans = Counter()
    for title, stem in CAPTURES.items():
        packets = read_capture(args.tshark, args.captures / (stem + ".pcapng"), args.address)
        for number, is_out, data in packets:
            if not is_out:
                continue
            op = data[3]
            commands[op][title] += 1
            first.setdefault(op, [title, number, data.hex()])
            if title == "ccs12-coverage" and op == 0x0C:
                fields = struct.unpack_from("<H4B6H", data, 4)
                scans[fields + (len(data) - 22,)] += 1
        if title in {"ccs12-operations", "ccs12-coverage"}:
            phases.extend(phase_rows(args.captures, stem, packets))
    write_csv(args.output / "commands.csv", ["opcode", *CAPTURES, "example_capture", "frame", "request_hex"],
              ([f"0x{op:02X}", *(commands[op][name] for name in CAPTURES), *first[op]] for op in sorted(commands)))
    write_csv(args.output / "phases.csv",
              ["capture", "operation", "marker_out", "marker_in", "first_data", "last_data", "out_packets", "op_counts"],
              phases)
    write_csv(args.output / "scan-formats.csv",
              ["bits", "shift", "transit_in", "end", "transit_out", "pre", "post", "delay", "repeats",
               "out_stride", "in_stride", "out_data_bytes", "requests"],
              ([*fields, count] for fields, count in scans.most_common()))


if __name__ == "__main__":
    main()
