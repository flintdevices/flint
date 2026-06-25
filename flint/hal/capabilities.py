from __future__ import annotations
from dataclasses import dataclass


@dataclass(frozen=True)
class DeviceCapabilities:
    """Static description of what the current device can do.

    Obtained via ctx.capabilities or ctx.hal.capabilities().
    """
    has_keyboard: bool
    display_width: int
    display_height: int
    has_dpad: bool = False
    soft_key_count: int = 4
    has_monitor_mode: bool = False
    has_csi: bool = False
