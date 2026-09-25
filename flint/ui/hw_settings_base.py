from __future__ import annotations

import dataclasses
from typing import Any

from PIL import Image  # noqa: F401 (kept for type annotations in subclasses)

from flint.core.hw_config import HwConfigStore, HwSlotConfig
from pixie.primitives import HEADER_H, draw_badge
from pixie.screens.form_screen_base import FormRow, FormScreenBase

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


class HwSettingsBase(FormScreenBase):
    """Base class for per-category hardware settings tools.

    Subclasses declare only class-level attributes:
        hw_category:     str  — key in HwConfig ("ir", "gps", etc.)
        pins_class:      type — frozen dataclass whose fields drive the pin form
        board_pins_attr: str  — attribute name on BoardProfile (e.g. "ir_pins")
    """

    category: str
    hw_category: str
    pins_class: type
    board_pins_attr: str

    def __init__(self) -> None:
        super().__init__("", [], button_label="SAVE")
        self._slot: HwSlotConfig = HwSlotConfig()
        self._profile: Any = None
        self._last_source: str = ""

    def init(self, ctx: Any) -> None:
        cfg = HwConfigStore.load()
        self._slot = getattr(cfg, self.hw_category)
        self._profile = getattr(ctx, "profile", None)

        has_onboard = self._onboard_pins() is not None
        choices = ([_SOURCE_ONBOARD] if has_onboard else []) + [_SOURCE_EXTERNAL, _SOURCE_NONE]
        label_map = {v: k for k, v in _SOURCE_KEY.items()}
        current_label = label_map.get(self._slot.source, _SOURCE_NONE)
        if current_label not in choices:
            current_label = choices[0]

        self._title = f"{self.category.upper()} SETTINGS"
        self._set_rows(self._build_rows(choices, current_label))
        self._last_source = self.values.get("source", "")

    def deinit(self, ctx: Any) -> None:
        pass

    def on_key(self, ctx: Any, key: str) -> str | None:  # type: ignore[override]
        result = super().on_key(key)
        if result == "SUBMIT":
            self._save(ctx)
            return "BACK"
        if result == "BACK":
            return "BACK"
        # Rebuild rows when source selection changes
        new_source = self.values.get("source", "")
        if new_source != self._last_source:
            self._last_source = new_source
            choices = self._rows[0].choices  # preserve current choices list
            self._set_rows(self._build_rows(choices, new_source))
        return None

    def render(self, draw: Any, img: Image.Image, theme: Any = None) -> None:
        super().render(draw, img, theme)
        self._draw_source_badge(draw, img)

    def _build_rows(self, choices: list[str], current_source: str) -> list[FormRow]:
        rows: list[FormRow] = [
            FormRow("source", "Source", "enum", current_source, choices=list(choices))
        ]
        if current_source == _SOURCE_EXTERNAL:
            for f in _pins_fields(self.pins_class):
                if not f.metadata.get("editable", True):
                    continue  # cap-bus descriptor/strategy field, not a user pin
                rows.append(FormRow(f.name, f.name, "int", 0, min=0))
        elif current_source == _SOURCE_ONBOARD:
            onboard = self._onboard_pins()
            if onboard is not None:
                for f in _pins_fields(type(onboard)):
                    val = getattr(onboard, f.name, None)
                    rows.append(FormRow(f.name, f.name, "readonly", str(val) if val is not None else "—"))
        return rows

    def _draw_source_badge(self, draw: Any, img: Image.Image) -> None:
        source_key = _SOURCE_KEY.get(self.values.get("source", ""), "none")
        variant = _BADGE_VARIANT.get(source_key, "muted")
        label = source_key.upper()
        badge_w = len(label) * 6 + 8
        w = img.width
        draw_badge(img, (w - badge_w - 4, 3, w - 4, HEADER_H - 3), label, draw=draw, variant=variant)

    def _onboard_pins(self) -> Any:
        if self._profile is None:
            return None
        return getattr(self._profile, self.board_pins_attr, None)

    def _save(self, ctx: Any) -> None:
        source_label = self.values.get("source", _SOURCE_NONE)
        source_key = _SOURCE_KEY.get(source_label, "none")
        pins: dict = {}
        if source_label == _SOURCE_EXTERNAL:
            for f in _pins_fields(self.pins_class):
                if not f.metadata.get("editable", True):
                    continue
                raw = self.values.get(f.name, "")
                if raw not in (None, "", 0):
                    try:
                        pins[f.name] = int(raw)
                    except (ValueError, TypeError):
                        pins[f.name] = raw
        cfg = HwConfigStore.load()
        setattr(cfg, self.hw_category, HwSlotConfig(source=source_key, pins=pins))
        HwConfigStore.save(cfg)
        self._slot = HwSlotConfig(source=source_key, pins=pins)
