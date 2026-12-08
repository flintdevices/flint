"""Persisted BadKB identity/behavior settings, configured via badkb_settings.py.

Kept separate from flint.core.prefs.Prefs (theme/menu/shortcuts): this config
is also handed to the HAL's hid_configure_gadget() to reconfigure the real
USB HID gadget, and its vid/pid/manufacturer/product defaults mirror the
values packaging/postinst's flint-hid-gadget.service creates the gadget
with at boot (ADR-0032).
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

DEFAULT_LAYOUT = "us"
DEFAULT_CONNECTION = "usb"
DEFAULT_MANUFACTURER = "flint"
DEFAULT_PRODUCT = "flint BadKB"
DEFAULT_VID = "1d6b"
DEFAULT_PID = "0104"

LAYOUT_CHOICES = [DEFAULT_LAYOUT]  # only "us" is implemented (flint/hal/real/hid.py)
CONNECTION_CHOICES = [DEFAULT_CONNECTION]  # "ble" is planned (no BLE HID HAL yet)


def _default_path() -> Path:
    return Path.home() / ".flint" / "badkb.json"


@dataclass
class BadKbConfig:
    layout: str = DEFAULT_LAYOUT
    connection: str = DEFAULT_CONNECTION
    manufacturer: str = DEFAULT_MANUFACTURER
    product: str = DEFAULT_PRODUCT
    vid: str = DEFAULT_VID
    pid: str = DEFAULT_PID


class BadKbConfigStore:
    @staticmethod
    def _path() -> Path:
        return _default_path()

    @staticmethod
    def load() -> BadKbConfig:
        path = BadKbConfigStore._path()
        try:
            data = json.loads(path.read_text())
            return BadKbConfig(
                layout=data.get("layout", DEFAULT_LAYOUT),
                connection=data.get("connection", DEFAULT_CONNECTION),
                manufacturer=data.get("manufacturer", DEFAULT_MANUFACTURER),
                product=data.get("product", DEFAULT_PRODUCT),
                vid=data.get("vid", DEFAULT_VID),
                pid=data.get("pid", DEFAULT_PID),
            )
        except Exception:
            return BadKbConfig()

    @staticmethod
    def save(cfg: BadKbConfig) -> None:
        path = BadKbConfigStore._path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(cfg), indent=2))
