"""Process-wide singleton tracking FindMy beacon state.

Keeps advertising alive after the tool screen exits and drives the
global status-bar icon.
"""
from __future__ import annotations

from flint.core.background_service import BackgroundServiceRuntime


class FindMyRuntime(BackgroundServiceRuntime):
    _ICON = chr(0xF3C5)  # fa-location-dot

    def __init__(self) -> None:
        super().__init__()
        self._active = False

    @property
    def active(self) -> bool:
        return self._active

    def mark_active(self) -> None:
        self._active = True
        self._add_icon()

    def mark_stopped(self) -> None:
        self._active = False
        self._remove_icon()


FINDMY_RUNTIME = FindMyRuntime()
