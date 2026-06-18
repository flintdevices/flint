"""Base class for process-wide background service singletons.

Owns icon list binding and add/remove so every background service
(web server, FindMy beacon, …) gets consistent status-bar icon management.
"""
from __future__ import annotations

from abc import ABC, abstractmethod


class BackgroundServiceRuntime(ABC):
    """Process-wide singleton that keeps a background service running across tool screens.

    Subclasses set ``_ICON`` to a single character (e.g. ``chr(0xF0AC)``) and
    call ``_add_icon()`` / ``_remove_icon()`` when their service starts or stops.

    Decorated with ``@flint_background_service`` to auto-register in ``ServiceRegistry``.
    """

    _ICON: str = ""

    def __init__(self) -> None:
        self._status_icons: list | None = None
        if getattr(self.__class__, "_flint_background_service", False):
            from flint.core.service_registry import ServiceRegistry
            ServiceRegistry.register(self)

    def bind_status_icons(self, icons: list) -> None:
        """Attach the shell's shared icon list so service status is reflected globally."""
        self._status_icons = icons

    def _add_icon(self) -> None:
        if self._status_icons is not None and self._ICON not in self._status_icons:
            self._status_icons.append(self._ICON)

    def _remove_icon(self) -> None:
        if self._status_icons is not None:
            try:
                self._status_icons.remove(self._ICON)
            except ValueError:
                pass

    def _switch_icon(self, glyph: str) -> None:
        """Replace *self._ICON* with *glyph* in the status bar.

        Pass ``""`` to restore *self._ICON*.
        """
        if self._status_icons is None:
            return
        self._remove_icon()
        target = glyph or self._ICON
        if target not in self._status_icons:
            self._status_icons.append(target)

    @abstractmethod
    def should_autostart(self, ctx) -> bool:
        """Return True if this service should start automatically at boot."""
        ...

    @abstractmethod
    def autostart(self, ctx) -> None:
        """Start the service in a background thread. Called only when should_autostart returns True."""
        ...
