"""Capture one CCS reference-board session with the USB hardware sniffer."""
import argparse
from datetime import datetime
from pathlib import Path
import subprocess
import time

SCRIPTS = Path(__file__).resolve().parent
ANALYSIS = SCRIPTS.parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session", choices=("ccs12", "ccs12-operations", "ccs21"))
    parser.add_argument("--sniffer", type=Path, default=ANALYSIS.parent / "build/usb-sniffer-src/bin/usb_sniffer_win.exe")
    parser.add_argument("--output", type=Path, default=ANALYSIS / "local")
    args = parser.parse_args()
    if args.session == "ccs21":
        ccs = Path("C:/ti/ccs2100/ccs")
        command = [ccs / "ccs_base/cloudagent/node.exe", ccs / "scripting/launcher.mjs", SCRIPTS / "read.js"]
    else:
        command = ["pwsh", "-NoProfile", "-File", SCRIPTS / "read-ccs12.ps1"]
        if args.session == "ccs12-operations":
            command.append("-Operations")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    output = args.output.resolve() / (args.session + "-" + stamp)
    output.mkdir(parents=True)
    capture = output / "session.pcapng"
    with (output / "sniffer.txt").open("wb") as log:
        sniffer = subprocess.Popen([args.sniffer, "--capture", "--fifo", capture, "--speed", "hs", "--fold"],
                                   stdout=log, stderr=subprocess.STDOUT)
        try:
            time.sleep(0.5)
            if sniffer.poll() is not None:
                raise RuntimeError(f"Sniffer exited before CCS started. See {log.name}")
            with (output / "ccs.txt").open("wb") as trace:
                result = subprocess.run(command, stdout=trace, stderr=subprocess.STDOUT, timeout=90)
            time.sleep(1)
        finally:
            if sniffer.poll() is None:
                sniffer.terminate()
            sniffer.wait(timeout=5)
    if not capture.is_file() or capture.stat().st_size == 0:
        raise RuntimeError(f"Missing USB capture in {output}")
    print(output)
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
