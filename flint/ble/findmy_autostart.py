"""Boot-time FindMy beacon resume.

Called from main.py when ``beacon_active`` was persisted as ``"1"``.
Runs in a daemon thread so it does not block the main loop.
"""
from __future__ import annotations

import threading
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from flint.hal.base import FlintHAL


def _resume(hal: "FlintHAL", tag_type_idx: int, interval_idx: int) -> None:
    from tools.ble.findmy_beacon import (
        _generate_keypair,
        _build_apple_payload,
        _build_samsung_payload,
        _build_tile_payload,
        _TAG_APPLE,
        _TAG_SAMSUNG,
    )
    from flint.ble.findmy_runtime import FINDMY_RUNTIME

    try:
        _, pub_x = _generate_keypair()
        mac_bytes = bytearray(pub_x[:6])
        mac_bytes[0] |= 0xC0
        mac = ":".join(f"{b:02X}" for b in mac_bytes)

        _TAG_TYPES = [_TAG_APPLE, _TAG_SAMSUNG, "Tile"]
        tag = _TAG_TYPES[tag_type_idx % len(_TAG_TYPES)]
        if tag == _TAG_APPLE:
            payload = _build_apple_payload(pub_x)
        elif tag == _TAG_SAMSUNG:
            payload = _build_samsung_payload(pub_x)
        else:
            payload = _build_tile_payload(pub_x)

        _INTERVALS = [1, 2, 5, 10]
        interval_ms = _INTERVALS[interval_idx % len(_INTERVALS)] * 1000

        hal.bt_findmy_advertise(payload, mac, interval_ms)
        FINDMY_RUNTIME.mark_active()
    except Exception:
        pass


def start(hal: "FlintHAL") -> None:
    """Resume beacon if it was active when the tool screen last exited."""
    try:
        tag_type_idx = int(hal.storage_get(None, "findmy_beacon", "tag_type") or "0")
        interval_idx = int(hal.storage_get(None, "findmy_beacon", "interval_idx") or "1")
    except (TypeError, ValueError):
        tag_type_idx = 0
        interval_idx = 1

    threading.Thread(
        target=_resume,
        args=(hal, tag_type_idx, interval_idx),
        daemon=True,
    ).start()
