"""Boot-time FindMy beacon resume.

Called from main.py when ``beacon_active`` was persisted as ``"1"``.
Runs in a daemon thread so it does not block the main loop.
"""
from __future__ import annotations

import threading
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from flint.hal.base import FlintHAL


def _resume(hal: "FlintHAL", tag_type_idx: int, interval_ms: int) -> None:
    from tools.ble.findmy_beacon import (
        _generate_keypair,
        _mac_from_key,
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

        hal.bt_findmy_advertise(payload, mac, interval_ms)
        FINDMY_RUNTIME.mark_active()
        print("[findmy] beacon resumed at boot", flush=True)
    except Exception as e:
        print(f"[findmy] autostart failed: {e}", flush=True)


def start(hal: "FlintHAL") -> None:
    """Resume beacon if it was active when the tool screen last exited."""
    try:
        active = hal.storage_get(None, "findmy_beacon", "beacon_active") == "1"
    except Exception:
        active = False

    if not active:
        return

    try:
        tag_type_idx = int(hal.storage_get(None, "findmy_beacon", "tag_type_idx") or "0")
    except Exception:
        tag_type_idx = 0

    try:
        interval_s = int(hal.storage_get(None, "findmy_beacon", "interval_s") or "2")
    except Exception:
        interval_s = 2

    threading.Thread(
        target=_resume,
        args=(hal, tag_type_idx, interval_s * 1000),
        daemon=True,
    ).start()
