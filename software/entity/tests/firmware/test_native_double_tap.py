"""Compile the real command body against a simulated GRBL planner, timer and coil."""

import shutil
import subprocess
from pathlib import Path


def test_guarded_double_tap_command(tmp_path):
    panel = Path(__file__).resolve().parents[2] / "firmware/entity-panel"
    firmware = tmp_path / "src/entity"
    firmware.mkdir(parents=True)
    for name in ("double_tap.cpp", "double_tap.h"):
        shutil.copy2(panel / "esp32" / name, firmware)
    for name in (
        "src/Grbl.h",
        "src/Spindles/PWMSpindle.h",
        "driver/timer.h",
        "soc/timer_group_struct.h",
    ):
        stub = tmp_path / name
        stub.parent.mkdir(exist_ok=True)
        stub.write_text('#include "stubs.h"\n', encoding="utf-8")
    fixture = panel / "host/double-tap"
    exe = tmp_path / "check"
    subprocess.run(
        [
            "c++",
            "-std=c++11",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-I",
            str(tmp_path),
            "-I",
            str(fixture),
            str(fixture / "check.cpp"),
            "-o",
            str(exe),
        ],
        check=True,
    )
    for args in ([exe], [exe, "timer-init-error"]):
        subprocess.run(args, check=True, timeout=10)
