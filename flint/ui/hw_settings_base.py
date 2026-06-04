from __future__ import annotations

import dataclasses
from typing import Any

from PIL import Image

from flint.core.hw_config import HwConfigStore, HwSlotConfig
from flint.display.config import ScaledDraw, _default_font, DISPLAY_HEIGHT
from flint.display.theme import CYAN_500, SUCCESS, TEXT_MUTED, TEXT_PRIMARY, TEXT_SIZE
from flint.ui.key_hints import render_key_hints
from flint.ui.theme import Theme as _Theme
from flint.ui.primitives import draw_tool_header, draw_badge, HEADER_H
from flint.ui.widgets.select_field import SelectField

_PAD_X = 6
_PAD_Y = 4
_ROW_H = 14
_HINT_H = 13
_SCROLL_W = 6

_SOURCE_ONBOARD  = "Onboard"
_SOURCE_EXTERNAL = "External"
_SOURCE_NONE     = "None"

_BADGE_VARIANT = {
    "onboard":  "success",
    "external": "cyan",
    "none":     "muted",
}

_SOURCE_KEY = {
    _SOURCE_ONBOARD:  "onboard",
    _SOURCE_EXTERNAL: "external",
    _SOURCE_NONE:     "none",
}


def _pins_fields(pins_class: type) -> tuple[dataclasses.Field, ...]:
    return dataclasses.fields(pins_class)


class HwSettingsBase:
    """Base class for per-category hardware settings tools.

    Subclasses declare class-level attributes only:
        hw_category:     str  — key in HwConfig ("ir", "gps", etc.)
        pins_class:      type — frozen dataclass whose fields drive the pin form
        board_pins_attr: str  — attribute name on BoardProfile (e.g. "ir_pins")
    """

    category: str
    hw_category: str
    pins_class: type
    board_pins_attr: str

    def __init__(self) -> None:
        self._slot: HwSlotConfig = HwSlotConfig()
        self._source_field: SelectField = SelectField("Source", [])
        self._pin_values: dict[str, str] = {}
        self._focus_idx: int = 0
        self._scroll_offset: int = 0
        self._profile: Any = None
        self._has_keyboard: bool = True

    def init(self, ctx: Any) -> None:
        cfg = HwConfigStore.load()
        self._slot = getattr(cfg, self.hw_category)
        self._profile = getattr(ctx, "profile", None)
        self._has_keyboard = getattr(getattr(ctx, "capabilities", None), "has_keyboard", True)

        has_onboard = self._onboard_pins() is not None
        choices = ([_SOURCE_ONBOARD] if has_onboard else []) + [_SOURCE_EXTERNAL, _SOURCE_NONE]

        label_map = {v: k for k, v in _SOURCE_KEY.items()}
        current_label = label_map.get(self._slot.source, _SOURCE_NONE)
        if current_label not in choices:
            current_label = choices[0]

        self._source_field = SelectField("Source", choices, current_label)
        self._pin_values = {
            f.name: str(self._slot.pins.get(f.name, ""))
            for f in _pins_fields(self.pins_class)
        }
        self._focus_idx = 0
        self._scroll_offset = 0

    def deinit(self, ctx: Any) -> None:
        pass

    def _onboard_pins(self) -> Any:
        if self._profile is None:
            return None
        return getattr(self._profile, self.board_pins_attr, None)

    def _is_external(self) -> bool:
        return self._source_field.value == _SOURCE_EXTERNAL

    def _is_onboard(self) -> bool:
        return self._source_field.value == _SOURCE_ONBOARD

    def _pin_fields(self) -> tuple[dataclasses.Field, ...]:
        return _pins_fields(self.pins_class)

    def _total_focus_items(self) -> int:
        if self._is_external():
            return 1 + len(self._pin_fields()) + 1  # source + pins + Save
        return 1 + 1  # source + Save

    def _save_focus_idx(self) -> int:
        return self._total_focus_items() - 1

    def on_key(self, ctx: Any, key: str) -> str | None:
        if key == "BACK":
            return "BACK"

        n = self._total_focus_items()

        if key == "UP":
            self._focus_idx = max(0, self._focus_idx - 1)
            self._clamp_scroll(ctx)
            return None

        if key == "DOWN":
            self._focus_idx = min(n - 1, self._focus_idx + 1)
            self._clamp_scroll(ctx)
            return None

        if self._focus_idx == 0:
            if key in ("LEFT", "RIGHT"):
                self._source_field.on_key(key)
                self._focus_idx = 0
                self._scroll_offset = 0
            return None

        if self._focus_idx == self._save_focus_idx():
            if key == "OK":
                self._save(ctx)
                return "BACK"
            return None

        # Pin field
        pin_idx = self._focus_idx - 1
        fields = self._pin_fields()
        if pin_idx >= len(fields):
            return None
        f = fields[pin_idx]
        current = self._pin_values.get(f.name, "")
        if key == "RIGHT":
            try:
                self._pin_values[f.name] = str(int(current) + 1)
            except ValueError:
                self._pin_values[f.name] = "0"
        elif key == "LEFT":
            try:
                self._pin_values[f.name] = str(max(0, int(current) - 1))
            except ValueError:
                self._pin_values[f.name] = "0"
        return None

    def _clamp_scroll(self, ctx: Any) -> None:
        h = getattr(getattr(ctx, "capabilities", None), "display_height", DISPLAY_HEIGHT)
        content_h = h - HEADER_H - _HINT_H
        visible = content_h // _ROW_H
        if self._focus_idx < self._scroll_offset:
            self._scroll_offset = self._focus_idx
        elif self._focus_idx >= self._scroll_offset + visible:
            self._scroll_offset = self._focus_idx - visible + 1

    def _save(self, ctx: Any) -> None:
        source_key = _SOURCE_KEY.get(self._source_field.value, "none")
        pins: dict = {}
        if self._is_external():
            for f in self._pin_fields():
                raw = self._pin_values.get(f.name, "")
                if raw:
                    try:
                        pins[f.name] = int(raw)
                    except ValueError:
                        pins[f.name] = raw

        cfg = HwConfigStore.load()
        setattr(cfg, self.hw_category, HwSlotConfig(source=source_key, pins=pins))
        HwConfigStore.save(cfg)
        self._slot = HwSlotConfig(source=source_key, pins=pins)

    def render(self, draw: ScaledDraw, img: Image.Image, theme: Any = None) -> None:
        t = theme or _Theme()
        w, h = img.width, img.height

        draw.rectangle([(0, 0), (w, h)], fill=t.bg)
        draw_tool_header(draw, img, f"{self.category.upper()}  SETTINGS")

        # Badge showing current source state
        source_key = _SOURCE_KEY.get(self._source_field.value, "none")
        badge_variant = _BADGE_VARIANT.get(source_key, "muted")
        badge_label = source_key.upper()
        badge_w = len(badge_label) * 6 + 8
        draw_badge(img, (w - badge_w - 4, 3, w - 4, HEADER_H - 3), badge_label, variant=badge_variant)

        font_sm = _default_font(TEXT_SIZE["sm"])
        font_xs = _default_font(TEXT_SIZE["xs"])
        content_h = h - HEADER_H - _HINT_H
        visible_rows = content_h // _ROW_H

        # Build row list: (label, value, focused, editable)
        rows: list[tuple[str, str, bool, bool]] = []
        rows.append(("Source", self._source_field.value, self._focus_idx == 0, True))

        if self._is_external():
            for i, f in enumerate(self._pin_fields()):
                focused = self._focus_idx == (i + 1)
                rows.append((f.name, self._pin_values.get(f.name, ""), focused, True))
        elif self._is_onboard():
            onboard = self._onboard_pins()
            if onboard is not None:
                for f in _pins_fields(type(onboard)):
                    val = getattr(onboard, f.name, None)
                    rows.append((f.name, str(val) if val is not None else "—", False, False))

        save_focused = self._focus_idx == self._save_focus_idx()
        rows.append(("[  SAVE  ]", "", save_focused, True))

        visible = rows[self._scroll_offset: self._scroll_offset + visible_rows]

        y = HEADER_H + _PAD_Y
        for label, value, focused, editable in visible:
            if focused:
                draw.rectangle([0, y - 1, w - _SCROLL_W - 1, y + _ROW_H - 2], fill=t.muted)

            if label.startswith("["):
                lx = w // 2 - len(label) * 3
                draw.text((lx, y), label, font=font_sm, fill=SUCCESS if focused else TEXT_PRIMARY)
            else:
                draw.text((_PAD_X, y), label, font=font_xs, fill=TEXT_PRIMARY if focused else TEXT_MUTED)
                if editable and value:
                    val_str = f"◄ {value} ►" if focused and label != "Source" else value
                    vx = w - _PAD_X - _SCROLL_W - draw.textlength(val_str, font=font_xs)
                    draw.text((vx, y), val_str, font=font_xs, fill=CYAN_500 if focused else TEXT_PRIMARY)
                elif value:
                    vx = w - _PAD_X - _SCROLL_W - draw.textlength(value, font=font_xs)
                    draw.text((vx, y), value, font=font_xs, fill=TEXT_MUTED)
            y += _ROW_H

        # Scroll indicators
        if self._scroll_offset > 0:
            draw.text((w - _SCROLL_W, HEADER_H + _PAD_Y), "▲", font=font_xs, fill=TEXT_MUTED)
        if self._scroll_offset + visible_rows < len(rows):
            draw.text((w - _SCROLL_W, h - _HINT_H - _ROW_H), "▼", font=font_xs, fill=TEXT_MUTED)

        render_key_hints(
            draw, img,
            hints=[("OK", "Save"), ("▲▼", "Focus"), ("◄ ►", "Change"), ("BACK", "Cancel")],
            has_keyboard=self._has_keyboard,
        )
