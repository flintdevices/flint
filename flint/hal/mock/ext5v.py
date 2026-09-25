"""In-memory EXT5V rail control for tests and the emulator — no hardware."""
from __future__ import annotations


class MockExt5vPower:
    def __init__(self) -> None:
        self._enabled = False

    def enable(self) -> None:
        self._enabled = True

    def disable(self) -> None:
        self._enabled = False

    def is_enabled(self) -> bool:
        return self._enabled
