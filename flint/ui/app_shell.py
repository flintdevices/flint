"""Flint adapter for pixie's AppShell.

Constructs the provider implementations (backed by HAL / FlintContext) and
delegates all rendering to pixie.AppShell using ScaledDraw as the draw
factory.
"""
from __future__ import annotations

import time
from typing import TYPE_CHECKING, Callable

from PIL import Image

import flint.display.theme  # noqa: F401 — triggers pixie.font.configure() with project TTF paths
from pixie.app_shell import AppShell as _PixieAppShell
from flint.config import FLINT_TARGET, TARGET_EMULATOR, EMULATOR_SCALE

if TYPE_CHECKING:
    from flint.core.context import FlintContext
    from flint.ui.nav_stack import NavStack
    from flint.ui.theme import Theme


def _render_scale() -> int:
    return EMULATOR_SCALE if FLINT_TARGET == TARGET_EMULATOR else 1


# Battery level and charging state change on a scale of minutes, but the status
# bar asked for them on every frame: on the real HAL that is two sysfs scans
# (0.9 ms + 3.2 ms measured on the device) per frame, ~7% of the frame budget.
_POWER_TTL_S = 10.0


class _FlintStatusProvider:
    """StatusProvider backed by a FlintContext."""

    def __init__(self, ctx: "FlintContext", clock: Callable[[], float] = time.monotonic) -> None:
        self._ctx = ctx
        self._clock = clock
        self._power_read_at: "float | None" = None
        self._battery: "int | None" = None
        self._charging: bool = False

    def _refresh_power(self) -> None:
        """Reads battery and charging together, at most once per _POWER_TTL_S."""
        now = self._clock()
        if self._power_read_at is not None and now - self._power_read_at < _POWER_TTL_S:
            return
        self._power_read_at = now
        try:
            pct = self._ctx.hal.sys_battery_percent()
            self._battery = min(pct, 100) if isinstance(pct, int) and pct >= 0 else None
        except Exception:
            self._battery = None
        try:
            self._charging = bool(self._ctx.hal.sys_battery_charging())
        except Exception:
            self._charging = False

    @property
    def module_name(self) -> str:
        return "FLINT"

    @property
    def battery(self) -> int | None:
        self._refresh_power()
        return self._battery

    @property
    def charging(self) -> bool:
        self._refresh_power()
        return self._charging

    @property
    def status_icons(self) -> list[str]:
        return list(self._ctx.status_icons)

    @property
    def time_str(self) -> str:
        from datetime import datetime
        return datetime.now().strftime("%H:%M")


class _FlintCapabilities:
    """Capabilities backed by a FlintContext."""

    def __init__(self, ctx: "FlintContext") -> None:
        self._ctx = ctx

    @property
    def display_width(self) -> int:
        return self._ctx.capabilities.display_width

    @property
    def display_height(self) -> int:
        return self._ctx.capabilities.display_height

    @property
    def has_keyboard(self) -> bool:
        return self._ctx.capabilities.has_keyboard

    @property
    def has_dpad(self) -> bool:
        return self._ctx.capabilities.has_dpad

    @property
    def soft_key_count(self) -> int:
        return self._ctx.capabilities.soft_key_count

    @property
    def action_slot_centers(self) -> tuple[int, ...]:
        return self._ctx.capabilities.action_slot_centers

    @property
    def action_slot_key_labels(self) -> tuple[str, ...]:
        return self._ctx.capabilities.action_slot_key_labels


def _scaled_draw_factory(scale: int):
    def _factory(img: Image.Image):
        from flint.display.config import ScaledDraw
        return ScaledDraw(img, scale=scale)
    return _factory


class AppShell(_PixieAppShell):
    """Flint-specific AppShell wired to FlintContext providers."""

    def __init__(
        self,
        stack: "NavStack",
        theme: "Theme",
        ctx: "FlintContext",
    ) -> None:
        ctx.theme = theme
        scale = _render_scale()
        super().__init__(
            stack=stack,
            theme=theme,
            status=_FlintStatusProvider(ctx),
            caps=_FlintCapabilities(ctx),
            draw_factory=_scaled_draw_factory(scale),
            render_scale=scale,
        )

    def render_web(self, web_scale: int) -> "Image.Image":
        return self.render(scale=web_scale, draw_factory=_scaled_draw_factory(web_scale))
