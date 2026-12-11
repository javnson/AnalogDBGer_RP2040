"""Build both UF2 images. Extra arguments are passed to CMake at configure time."""
import os
import subprocess
import sys
from pathlib import Path

src = Path(__file__).resolve().parent
out = src.parent / "build" / "mapped-probe"
sdk = Path.home() / ".pico-sdk"
paths = {"PICO_SDK_PATH": sdk / "sdk/2.2.0",
         "PICO_TOOLCHAIN_PATH": sdk / "toolchain/14_2_Rel1",
         "picotool_DIR": sdk / "picotool/2.2.0-a4/picotool",
         "pioasm_DIR": sdk / "tools/2.2.0/pioasm"}
args = [f"-D{k}={Path(os.getenv(k, v)).as_posix()}" for k, v in paths.items()]
subprocess.run(["cmake", "-S", src, "-B", out, "-G", "Ninja", *args, *sys.argv[1:]], check=True)
subprocess.run(["cmake", "--build", out, "--parallel", "8"], check=True)
