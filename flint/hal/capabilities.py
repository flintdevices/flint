from __future__ import annotations
import enum
from dataclasses import dataclass


class PixelFormat(enum.Enum):
    RGB565   = "rgb565"    # ST7789 and most TFT displays
    MONO1BIT = "mono1bit"  # E-ink black/white (1 bit per pixel)
    GREY4BIT = "grey4bit"  # E-ink greyscale (4 bits per pixel, future)


@dataclass(frozen=True)
class DeviceCapabilities:
    """Static description of what the current device can do.

    Obtained via ctx.capabilities or ctx.hal.capabilities().
    """
    has_keyboard: bool
    display_width: int
    display_height: int
    pixel_format: PixelFormat = PixelFormat.RGB565
    display_refresh_interval_ms: int = 0   # 0 = no constraint (TFT ≥30 fps)
    has_dpad: bool = False
    soft_key_count: int = 4
    has_monitor_mode: bool = False
    has_csi: bool = False
    web_scale: int = 1  # upscale factor applied before broadcasting to web clients; use >1 for low-res displays
