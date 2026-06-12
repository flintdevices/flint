"""Process-wide singleton tracking FindMy beacon state.

Keeps advertising alive after the tool screen exits and drives the
global status-bar icon.
"""
from __future__ import annotations

from flint.core.background_service import BackgroundServiceRuntime
from flint.core.service_registry import flint_background_service


@flint_background_service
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

    def should_autostart(self, ctx) -> bool:
        try:
            return ctx.hal.storage_get(None, "findmy_beacon", "beacon_active") == "1"
        except Exception:
            return False

    def autostart(self, ctx) -> None:
        from flint.ble.findmy_autostart import start as findmy_start
        findmy_start(ctx.hal)


FINDMY_RUNTIME = FindMyRuntime()
