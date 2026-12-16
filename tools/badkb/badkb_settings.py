"""BadKB settings: keyboard layout, connection, USB gadget identity (manufacturer,
product, VID/PID), randomize VID/PID, restore defaults — mirrors the Bad USB/BLE
config screen in the Flipper Zero Momentum firmware. See ADR-0032 for how VID/PID
and the manufacturer/product strings reach the real USB HID gadget.
"""
from __future__ import annotations

import random
from typing import Any

from flint.core.errors import FlintHWUnavailableError
from flint.core.i18n import N_, tr
from flint.core.tool import flint_tool
from pixie.keys import KEY1, KEY2, KEY3
from pixie.screens.form_screen_base import FormRow, FormScreenBase
from pixie.widgets import Modal
from tools.badkb._config import (
    CONNECTION_CHOICES,
    DEFAULT_MANUFACTURER,
    DEFAULT_PID,
    DEFAULT_PRODUCT,
    DEFAULT_VID,
    LAYOUT_CHOICES,
    BadKbConfig,
    BadKbConfigStore,
)


def _random_hex4() -> str:
    # Avoid 0x0000: USB-IF treats it as "no vendor" and some hosts reject it.
    return f"{random.randint(1, 0xFFFF):04x}"


@flint_tool
class BadKbSettingsTool(FormScreenBase):
    id = "badkb_settings"
    name = N_("Settings")
    category = N_("BadKB")
    icon = None
    help_text = N_("""\
Configure the BadKB keyboard layout, connection and USB identity.

# Controls
▲▼      Navigate
◄ ►     Change value
OK      Edit text field
4       Save
5       Randomize VID/PID
6       Restore defaults
ESC     Exit
""")

    def __init__(self, config_store: Any = BadKbConfigStore) -> None:
        self._store = config_store
        cfg = BadKbConfig()
        rows = self._build_rows(cfg)
        super().__init__(tr("BADKB SETTINGS"), rows, button_label=None)
        self._ctx: Any = None
        self._modal: Modal | None = None

    def _build_rows(self, cfg: BadKbConfig) -> list[FormRow]:
        return [
            FormRow("layout", tr("Layout"), "enum", cfg.layout, choices=list(LAYOUT_CHOICES)),
            FormRow("connection", tr("Connection"), "enum", cfg.connection, choices=list(CONNECTION_CHOICES)),
            FormRow("manufacturer", tr("Manufacturer"), "string", cfg.manufacturer),
            FormRow("product", tr("Product"), "string", cfg.product),
            FormRow("vid", tr("VID"), "string", cfg.vid),
            FormRow("pid", tr("PID"), "string", cfg.pid),
        ]

    def init(self, ctx: Any) -> None:
        self._ctx = ctx
        self._modal = None
        self._set_rows(self._build_rows(self._store.load()))

    def deinit(self, ctx: Any) -> None:
        pass

    def _action_labels(self) -> list[str] | None:
        return [tr("Save"), tr("Rand"), tr("Reset")]

    def on_key(self, ctx: Any, key: str) -> str | tuple | None:  # type: ignore[override]
        if self._modal is not None and self._modal.active:
            self._modal.on_key(key)
            if not self._modal.active:
                self._modal = None
            return None
        if key == KEY1:
            return "BACK" if self._save() else None
        if key == KEY2:
            self._randomize()
            return None
        if key == KEY3:
            self._modal = Modal(
                tr("RESTORE DEFAULTS"),
                tr("Reset layout, connection, manufacturer, product, VID and PID to their defaults?"),
                on_result=self._on_restore_confirmed,
            )
            return None
        return super().on_key(key)

    def _current_config(self) -> BadKbConfig:
        return BadKbConfig(
            layout=self.values.get("layout", LAYOUT_CHOICES[0]),
            connection=self.values.get("connection", CONNECTION_CHOICES[0]),
            manufacturer=str(self.values.get("manufacturer", DEFAULT_MANUFACTURER)),
            product=str(self.values.get("product", DEFAULT_PRODUCT)),
            vid=str(self.values.get("vid", DEFAULT_VID)),
            pid=str(self.values.get("pid", DEFAULT_PID)),
        )

    def _save(self) -> bool:
        cfg = self._current_config()
        if self._ctx is not None and hasattr(self._ctx, "hal"):
            try:
                self._ctx.hal.hid_configure_gadget(cfg.manufacturer, cfg.product, cfg.vid, cfg.pid)
            except (ValueError, FlintHWUnavailableError) as exc:
                self._modal = Modal(
                    tr("INVALID SETTINGS"), str(exc), confirm=tr("OK"), cancel=tr("OK"))
                return False
        self._store.save(cfg)
        return True

    def _randomize(self) -> None:
        self.set_value("vid", _random_hex4())
        self.set_value("pid", _random_hex4())

    def _on_restore_confirmed(self, confirmed: bool) -> None:
        if not confirmed:
            return
        self._set_rows(self._build_rows(BadKbConfig()))

    def render(self, draw: Any, img: Any, theme: Any = None) -> None:
        super().render(draw, img, theme)
        if self._modal is not None and self._modal.active:
            self._modal.render(draw, img, theme)
