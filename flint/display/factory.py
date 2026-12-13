"""Display backend factory.

Selects the correct Display implementation based on target, capabilities,
and environment. All backend selection logic lives here — main.py only calls
build_display(caps).
"""
from __future__ import annotations

import os
from typing import TYPE_CHECKING

from flint.config import FLINT_TARGET, HEADLESS, TARGET_EMULATOR, TARGET_FLIPPERONE
from flint.display.base import Display

if TYPE_CHECKING:
    from flint.hal.capabilities import DeviceCapabilities


def build_display(caps: "DeviceCapabilities | None" = None) -> Display:
    if HEADLESS:
        from flint.display.null_display import NullDisplay
        return NullDisplay()

    if caps is not None:
        from flint.hal.capabilities import PixelFormat
        if caps.pixel_format == PixelFormat.MONO1BIT:
            from flint.display.eink_display import EinkDisplay
            from flint.hal.real.spi_gpio import RpiSpiGpio
            return EinkDisplay(caps, transport=RpiSpiGpio(spi_mode=0b00, max_speed_hz=4_000_000))

    if FLINT_TARGET == TARGET_FLIPPERONE:
        raise NotImplementedError("Flipper One target is not yet implemented")

    backend = os.environ.get("FLINT_DISPLAY_BACKEND", "auto").strip().lower()
    if backend not in {"auto", "framebuffer", "wayland"}:
        raise ValueError(f"Unsupported FLINT_DISPLAY_BACKEND: {backend!r}")
    if backend == "framebuffer":
        from flint.display.framebuffer import FramebufferDisplay
        return FramebufferDisplay(caps)
    if backend == "wayland":
        from flint.display.wayland_sdl_display import WaylandSDLDisplay
        return WaylandSDLDisplay(caps)

    if FLINT_TARGET == TARGET_EMULATOR:
        from flint.display.pygame_display import PygameDisplay
        return PygameDisplay(caps)

    if os.environ.get("WAYLAND_DISPLAY"):
        from flint.display.wayland_sdl_display import WaylandSDLDisplay
        return WaylandSDLDisplay(caps)

    from flint.display.framebuffer import FramebufferDisplay
    return FramebufferDisplay(caps)
