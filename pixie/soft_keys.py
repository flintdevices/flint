"""Input-agnostic soft-key footer bar.

SoftKeyBar replaces key_hints.py for new screens.  It renders differently
depending on device capabilities:
- Cardputer (soft_key_count > 0): each slot shows its label; KEY1-KEY4 activate
- Flipper One (has_dpad=True, soft_key_count=0): focused slot has a filled
  border; LEFT/RIGHT navigate slots, OK activates.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from pixie.font import load_font
from pixie.layout import text_row_height
from pixie.tokens import STONE_700, TEXT_SIZE

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget
    from pixie.theme_provider import ThemeProvider
    from pixie.capabilities import Capabilities

# Slot labels are drawn in TEXT_SIZE["xs"]; height derived from font metrics
# (ADR-0020).
_BAR_H = text_row_height(TEXT_SIZE["xs"])
BAR_H = _BAR_H


@dataclass
class SoftKey:
    label: str
    action: str
    enabled: bool = True


class SoftKeyBar:
    def __init__(self, keys: list[SoftKey]) -> None:
        self._keys = keys[:4]  # max 4 slots
        self._focus = self._first_enabled(0)

    def _first_enabled(self, from_idx: int) -> int:
        for i in range(from_idx, len(self._keys)):
            if self._keys[i].enabled:
                return i
        return from_idx

    def _prev_enabled(self, from_idx: int) -> int:
        for i in range(from_idx - 1, -1, -1):
            if self._keys[i].enabled:
                return i
        # wrap
        for i in range(len(self._keys) - 1, from_idx, -1):
            if self._keys[i].enabled:
                return i
        return from_idx

    def _next_enabled(self, from_idx: int) -> int:
        for i in range(from_idx + 1, len(self._keys)):
            if self._keys[i].enabled:
                return i
        # wrap
        for i in range(0, from_idx):
            if self._keys[i].enabled:
                return i
        return from_idx

    @property
    def focused_index(self) -> int:
        return self._focus

    def on_key(self, key: str) -> str | None:
        if key == "RIGHT":
            self._focus = self._next_enabled(self._focus)
            return None
        if key == "LEFT":
            self._focus = self._prev_enabled(self._focus)
            return None
        if key == "OK":
            k = self._keys[self._focus]
            if k.enabled:
                return k.action
            return None
        # Cardputer function keys KEY1-KEY4 map directly to slots
        for i, kname in enumerate(("KEY1", "KEY2", "KEY3", "KEY4")):
            if key == kname and i < len(self._keys) and self._keys[i].enabled:
                return self._keys[i].action
        return None

    def render(
        self,
        draw: "RenderTarget",
        img: "Image.Image",
        theme: "ThemeProvider",
        caps: "Capabilities | None" = None,
    ) -> None:
        w, h = img.width, img.height
        y0 = h - _BAR_H

        draw.line([(0, y0), (w, y0)], fill=STONE_700, width=1)

        if not self._keys:
            return

        font = load_font(TEXT_SIZE["xs"])
        n = len(self._keys)
        slot_w = w // n

        has_dpad = caps.has_dpad if caps else False

        for i, key in enumerate(self._keys):
            x0 = i * slot_w
            x1 = x0 + slot_w - 1
            focused = (i == self._focus)
            enabled = key.enabled

            label_color = theme.fg if (focused and enabled) else (
                theme.muted if enabled else STONE_700
            )

            if focused and has_dpad:
                draw.rectangle([x0, y0 + 1, x1, h - 1], fill=STONE_700)

            draw.rectangle([x0, y0 + 1, x1, h - 1], fill=None, outline=STONE_700, width=1)
            if focused:
                draw.rectangle([x0, y0 + 1, x1, h - 1], fill=None, outline=theme.accent, width=1)

            try:
                lw = int(draw.textlength(key.label, font=font))
            except Exception:
                lw = len(key.label) * 5
            lx = x0 + (slot_w - lw) // 2
            draw.text((lx, y0 + 2), key.label, fill=label_color, font=font)
