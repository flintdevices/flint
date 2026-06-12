"""Process-wide registry for background service singletons."""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from flint.core.background_service import BackgroundServiceRuntime


class ServiceRegistry:
    _instances: list["BackgroundServiceRuntime"] = []

    @classmethod
    def register(cls, instance: "BackgroundServiceRuntime") -> None:
        if instance not in cls._instances:
            cls._instances.append(instance)

    @classmethod
    def bind_status_icons(cls, icons: list) -> None:
        for svc in cls._instances:
            svc.bind_status_icons(icons)

    @classmethod
    def autostart_all(cls, ctx) -> None:
        for svc in cls._instances:
            try:
                if svc.should_autostart(ctx):
                    svc.autostart(ctx)
            except Exception as exc:
                print(f"[services] autostart failed for {type(svc).__name__}: {exc}", flush=True)


def flint_background_service(cls):
    """Mark a BackgroundServiceRuntime subclass for auto-registration on instantiation."""
    cls._flint_background_service = True
    return cls
