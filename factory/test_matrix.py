"""Build all 15 non-empty combinations, including nonconsecutive GPIO and both UART paths."""
import copy
from itertools import combinations
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from build import ROOT, build
from config import SIGNALS, validate


def main():
    default = json.loads((Path(__file__).with_name("pico-default.json")).read_text())
    for invalid in ("pin overlap", "reserved", "internal pin", "LED overlap", "empty"):
        c = copy.deepcopy(default)
        if invalid == "empty":
            for f in c["features"].values():
                f["enabled"] = False
        elif invalid == "LED overlap":
            c["features"]["dap"]["leds"]["busy"]["pin"] = 20
        else:
            c["features"]["al"]["pins"]["tdi"] = {"pin overlap": 3, "reserved": 6, "internal pin": 24}[invalid]
        try:
            validate(c)
        except ValueError:
            continue
        raise AssertionError(invalid)
    (ROOT / "build").mkdir(exist_ok=True)
    with TemporaryDirectory(dir=ROOT / "build") as folder:
        for count in range(1, 5):
            for enabled in combinations(SIGNALS, count):
                c = copy.deepcopy(default)
                for k, feature in c["features"].items():
                    feature["enabled"] = k in enabled
                if count != 4:
                    c["features"]["al"]["pins"]["tdi"] = 28
                    c["features"]["xds"]["pins"]["tck"] = 27
                    c["features"]["dap"]["pins"]["swclk"] = 26
                    c["features"]["dap"]["leds"]["busy"] = dict(pin=25, active_low=False)
                    c["features"]["xds"]["leds"]["busy"]["active_low"] = True
                    c["features"]["cdc"]["leds"]["tx"]["pin"] = None
                    c["features"]["cdc"]["pins"] = dict(tx=20, rx=9) if count == 1 else dict(tx=1, rx=0)
                    if count == 1:
                        c["reserved"] = []
                path = build(c, Path(folder))
                assert (path / "drivers/install.ps1").is_file()
                print("PASS", "+".join(enabled), flush=True)


if __name__ == "__main__":
    main()

