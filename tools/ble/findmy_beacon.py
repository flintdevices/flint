from __future__ import annotations

import threading
from typing import Any

from PIL import Image

from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import (
    BG_SECONDARY,
    CYAN_500,
    ERROR,
    STONE_700,
    SUCCESS,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    WARNING,
    BG_ELEVATED,
)
from flint.ui.key_hints import HINT_H, render_key_hints

_HEADER_H = 18
_PAD_X = 4
_PAD_Y = 2
_ROW_H = 16

# Tag type definitions: (label, payload_size, company_id_bytes, type_bytes)
# AirTag and Samsung use 31-byte Apple Nearby Info; Tile uses its own 21-byte format.
_TAG_APPLE = "AirTag"
_TAG_SAMSUNG = "Samsung"
_TAG_TILE = "Tile"


def _build_apple_payload(pub_key_x: bytes) -> bytes:
    """Build a 31-byte OpenHaystack Apple FindMy advertisement payload."""
    adv = bytearray(31)
    adv[0] = 0x1E       # length (30 follows)
    adv[1] = 0xFF       # AD type: manufacturer specific
    adv[2] = 0x4C       # Apple company ID low byte
    adv[3] = 0x00       # Apple company ID high byte
    adv[4] = 0x12       # type: FindMy
    adv[5] = 0x19       # length: 25
    adv[6] = 0x00       # status
    # bytes 7-28: public key bytes 6-27
    adv[7:29] = pub_key_x[6:28]
    # byte 29: top 2 bits of key byte 0
    adv[29] = (pub_key_x[0] >> 6) & 0x03
    adv[30] = 0x00
    return bytes(adv)


def _build_samsung_payload(pub_key_x: bytes) -> bytes:
    """Build a 31-byte Samsung SmartTag-style advertisement."""
    adv = bytearray(31)
    adv[0] = 0x1E
    adv[1] = 0xFF
    adv[2] = 0x75       # Samsung company ID low byte
    adv[3] = 0x00       # Samsung company ID high byte
    adv[4] = 0x42       # SmartTag type
    adv[5] = 0x09       # length
    adv[6:12] = pub_key_x[:6]
    return bytes(adv)


def _build_tile_payload(pub_key_x: bytes) -> bytes:
    """Build a 21-byte Tile SmartTag-style advertisement."""
    adv = bytearray(21)
    adv[0] = 0x14
    adv[1] = 0xFF
    adv[2] = 0x80       # Tile company ID low byte
    adv[3] = 0x03       # Tile company ID high byte
    adv[4] = 0x02       # version
    adv[5:11] = pub_key_x[:6]
    return bytes(adv)


def _mac_from_key(pub_key_x: bytes) -> str:
    """Derive the beacon MAC from the first 6 bytes of the public key X coordinate."""
    mac_bytes = bytearray(pub_key_x[:6])
    mac_bytes[0] |= 0xC0  # set top 2 bits (static random address)
    return ":".join(f"{b:02X}" for b in mac_bytes)


def _generate_keypair() -> tuple[bytes, bytes]:
    """Generate a P-224 ECDH key pair; returns (private_key_bytes, public_key_x_bytes)."""
    from cryptography.hazmat.backends import default_backend
    from cryptography.hazmat.primitives.asymmetric import ec

    private_key = ec.generate_private_key(ec.SECP224R1(), default_backend())
    pub_x = private_key.public_key().public_numbers().x.to_bytes(28, byteorder="big")
    priv_bytes = private_key.private_numbers().private_value.to_bytes(28, byteorder="big")
    return priv_bytes, pub_x


@flint_tool
class FindMyBeaconTool:
    id = "findmy_beacon"
    name = "FindMy Beacon"
    category = "BLE"
    icon = chr(0xF3C5)  # fa-location-dot

    _TAG_TYPES = [_TAG_APPLE, _TAG_SAMSUNG, _TAG_TILE]
    _INTERVALS = [1, 2, 5, 10]  # seconds
    _TX_POWERS = [0, -4, -8, -12]  # dBm offsets

    _num_rows = 4  # tag type, interval, tx power, mac display

    def __init__(self) -> None:
        self._tag_type_idx: int = 0
        self._interval_idx: int = 1  # 2s default
        self._tx_idx: int = 0
        self._pub_key_x: bytes | None = None
        self._mac: str = "??:??:??:??:??:??"
        self._error: str | None = None
        self._cursor: int = 0
        self._ctx: Any = None
        self._lock = threading.Lock()

    def init(self, ctx) -> None:
        from flint.ble.findmy_runtime import FINDMY_RUNTIME
        self._ctx = ctx
        self._error = None
        FINDMY_RUNTIME.bind_status_icons(ctx.status_icons)

        # Load persisted config.
        def _load_int(key: str, default: int) -> int:
            try:
                return int(ctx.hal.storage_get(None, self.id, key) or default)
            except (TypeError, ValueError):
                return default

        self._tag_type_idx = _load_int("tag_type", 0)
        self._interval_idx = _load_int("interval_idx", 1)
        self._tx_idx = _load_int("tx_power_idx", 0)

        # If beacon was active before exit but not currently advertising, re-arm.
        beacon_was_active = ctx.hal.storage_get(None, self.id, "beacon_active") == "1"
        if beacon_was_active and not FINDMY_RUNTIME.active:
            self._pub_key_x = None
            self._mac = "GENERATING..."
            threading.Thread(target=self._generate_key_and_resume, daemon=True).start()
        elif not FINDMY_RUNTIME.active:
            self._pub_key_x = None
            self._mac = "GENERATING..."
            threading.Thread(target=self._generate_key, daemon=True).start()
        # else: beacon already running from autostart — pub_key unknown in this
        # session but MAC display will show placeholder until user regenerates.

    def _generate_key(self) -> None:
        try:
            _, pub_x = _generate_keypair()
            with self._lock:
                self._pub_key_x = pub_x
                self._mac = _mac_from_key(pub_x)
        except Exception as e:
            self._error = f"keygen: {e}"

    def _generate_key_and_resume(self) -> None:
        """Generate keypair, advertise, and mark runtime active."""
        try:
            _, pub_x = _generate_keypair()
            with self._lock:
                self._pub_key_x = pub_x
                self._mac = _mac_from_key(pub_x)
            mac, payload = self._build_beacon_for_tag(self._tag_type_idx)
            interval_ms = self._INTERVALS[self._interval_idx] * 1000
            self._ctx.hal.bt_findmy_advertise(payload, mac, interval_ms)
            from flint.ble.findmy_runtime import FINDMY_RUNTIME
            FINDMY_RUNTIME.mark_active()
            self._error = None
        except Exception as e:
            self._error = str(e)

    def deinit(self, ctx) -> None:
        # UI-only reset. Radio keeps running.
        self._error = None
        self._cursor = 0

    def _build_beacon_for_tag(self, tag_idx: int) -> tuple[str, bytes]:
        """Return (mac_str, payload_bytes) for the current key and tag type."""
        if self._pub_key_x is None:
            raise RuntimeError("no key pair generated")
        tag = self._TAG_TYPES[tag_idx]
        if tag == _TAG_APPLE:
            payload = _build_apple_payload(self._pub_key_x)
        elif tag == _TAG_SAMSUNG:
            payload = _build_samsung_payload(self._pub_key_x)
        else:
            payload = _build_tile_payload(self._pub_key_x)
        return self._mac, payload

    def _toggle_beacon(self) -> None:
        from flint.ble.findmy_runtime import FINDMY_RUNTIME
        with self._lock:
            if FINDMY_RUNTIME.active:
                try:
                    self._ctx.hal.bt_findmy_stop()
                except Exception as e:
                    self._error = str(e)
                FINDMY_RUNTIME.mark_stopped()
                self._ctx.hal.storage_set(None, self.id, "beacon_active", "0")
            else:
                try:
                    mac, payload = self._build_beacon_for_tag(self._tag_type_idx)
                    interval_ms = self._INTERVALS[self._interval_idx] * 1000
                    self._ctx.hal.bt_findmy_advertise(payload, mac, interval_ms)
                    FINDMY_RUNTIME.mark_active()
                    self._ctx.hal.storage_set(None, self.id, "beacon_active", "1")
                    self._error = None
                except Exception as e:
                    self._error = str(e)

    def on_key(self, ctx, key: str) -> str | None:
        if key == "BACK":
            return "BACK"

        if key in ("TAB", "KEY1"):
            self._toggle_beacon()
            return None

        if key == "DOWN":
            self._cursor = (self._cursor + 1) % self._num_rows
        elif key == "UP":
            self._cursor = (self._cursor - 1) % self._num_rows
        elif key in ("LEFT", "RIGHT"):
            delta = 1 if key == "RIGHT" else -1
            if self._cursor == 0:
                self._tag_type_idx = (self._tag_type_idx + delta) % len(self._TAG_TYPES)
                self._ctx.hal.storage_set(None, self.id, "tag_type", str(self._tag_type_idx))
            elif self._cursor == 1:
                self._interval_idx = (self._interval_idx + delta) % len(self._INTERVALS)
                self._ctx.hal.storage_set(None, self.id, "interval_idx", str(self._interval_idx))
            elif self._cursor == 2:
                self._tx_idx = (self._tx_idx + delta) % len(self._TX_POWERS)
                self._ctx.hal.storage_set(None, self.id, "tx_power_idx", str(self._tx_idx))
            # row 3 is MAC display — read-only, LEFT/RIGHT regenerates the key
            elif self._cursor == 3:
                try:
                    _, pub_x = _generate_keypair()
                    with self._lock:
                        self._pub_key_x = pub_x
                        self._mac = _mac_from_key(pub_x)
                    from flint.ble.findmy_runtime import FINDMY_RUNTIME
                    if FINDMY_RUNTIME.active:
                        self._ctx.hal.bt_findmy_stop()
                        FINDMY_RUNTIME.mark_stopped()
                        self._toggle_beacon()
                except Exception as e:
                    self._error = str(e)

        return None

    def render(self, draw: ScaledDraw, img: Image.Image, theme=None) -> None:
        from flint.ui.theme import Theme
        from flint.ble.findmy_runtime import FINDMY_RUNTIME

        t = theme or Theme()
        w, h = img.width, img.height
        font_sm = _default_font(t.font_size_sm)
        font_xs = _default_font(max(t.font_size_sm - 2, 8))

        # Background
        draw.rectangle([(0, 0), (w, h)], fill=(7, 8, 16))

        # Header
        draw.rectangle([(0, 0), (w, _HEADER_H)], fill=BG_SECONDARY)
        status_color = SUCCESS if FINDMY_RUNTIME.active else TEXT_MUTED
        status_text = "ACTIVE" if FINDMY_RUNTIME.active else "IDLE"
        draw.text((_PAD_X, 4), "FINDMY BEACON", font=font_sm, fill=TEXT_PRIMARY)
        draw.text((w - 52, 4), status_text, font=font_sm, fill=status_color)

        # Separator
        draw.line([(0, _HEADER_H), (w, _HEADER_H)], fill=STONE_700)

        # Content area
        content_top = _HEADER_H + _PAD_Y + 4
        content_bottom = h - HINT_H - _PAD_Y

        rows = [
            ("TAG TYPE", self._TAG_TYPES[self._tag_type_idx]),
            ("INTERVAL", f"{self._INTERVALS[self._interval_idx]}s"),
            ("TX POWER", f"{self._TX_POWERS[self._tx_idx]:+d} dBm"),
            ("MAC", self._mac),
        ]

        y = content_top
        for i, (label, value) in enumerate(rows):
            is_selected = i == self._cursor
            row_fill = BG_ELEVATED if is_selected else None
            if row_fill:
                draw.rectangle(
                    [(_PAD_X - 2, y - 1), (w - _PAD_X + 2, y + _ROW_H - 2)],
                    fill=row_fill,
                )
            label_color = CYAN_500 if is_selected else TEXT_SECONDARY
            value_color = TEXT_PRIMARY if is_selected else TEXT_MUTED
            draw.text((_PAD_X, y), label, font=font_xs, fill=label_color)
            draw.text((_PAD_X + 80, y), value, font=font_xs, fill=value_color)
            y += _ROW_H

        # Error line
        if self._error:
            draw.text(
                (_PAD_X, content_bottom - _ROW_H),
                self._error[:48],
                font=font_xs,
                fill=ERROR,
            )

        # Row 3 hint
        if self._cursor == 3:
            draw.text(
                (_PAD_X, content_bottom - _ROW_H - (2 if not self._error else _ROW_H + 2)),
                "◄ ► regen key",
                font=font_xs,
                fill=WARNING,
            )

        render_key_hints(
            draw,
            img,
            hints=[("TAB", "Toggle"), ("◄ ►", "Change"), ("▲▼", "Move"), ("BACK", "Exit")],
        )
