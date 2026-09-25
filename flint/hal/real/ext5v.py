"""Ext5vPower — EXT5V rail control via the `ext_5v_out` LED-class sysfs node.

On the CardputerZero `/sys/class/leds/ext_5v_out/brightness` is root:gpio 664,
so a member of the `gpio` group (which `pi` is) can toggle it without sudo.
The Cap's 3.3 V rail / antenna path depends on EXT5V. This adapter is plain
sysfs file I/O — the only side effect is the write, so it is unit-testable
against a temp file.
"""
from __future__ import annotations

_DEFAULT_PATH = "/sys/class/leds/ext_5v_out/brightness"


class Ext5vPower:
    def __init__(self, brightness_path: str = _DEFAULT_PATH, on_value: int = 1) -> None:
        self._path = brightness_path
        self._on = on_value

    def _read(self) -> int:
        try:
            with open(self._path) as f:
                return int(f.read().strip() or "0")
        except (OSError, ValueError):
            return 0

    def _write(self, value: int) -> None:
        with open(self._path, "w") as f:
            f.write(str(value))

    def enable(self) -> None:
        # Leave system-owned state untouched when already on (vendor behaviour).
        if self._read() <= 0:
            self._write(self._on)

    def disable(self) -> None:
        self._write(0)

    def is_enabled(self) -> bool:
        return self._read() > 0
