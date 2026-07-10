from __future__ import annotations

import threading
import time
from typing import Any, Callable


from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import ERROR, WARNING
from flint.ui.key_hints import HINT_H
from flint.ui.primitives import HEADER_H, draw_badge
from flint.ui.theme import Theme
from pixie.screens.form_screen_base import FormRow, FormScreenBase
from pixie.screens.param_screen import ParamDef
from flint.ble.findmy_runtime import FINDMY_RUNTIME

_TAG_APPLE   = "AirTag"
_TAG_SAMSUNG = "Samsung"
_TAG_TILE    = "Tile"


def _build_apple_payload(pub_key_x: bytes) -> bytes:
    adv = bytearray(31)
    adv[0] = 0x1E
    adv[1] = 0xFF
    adv[2] = 0x4C
    adv[3] = 0x00
    adv[4] = 0x12
    adv[5] = 0x19
    adv[6] = 0x00
    adv[7:29] = pub_key_x[6:28]
    adv[29] = (pub_key_x[0] >> 6) & 0x03
    adv[30] = 0x00
    return bytes(adv)


def _build_samsung_payload(pub_key_x: bytes) -> bytes:
    adv = bytearray(31)
    adv[0] = 0x1E
    adv[1] = 0xFF
    adv[2] = 0x75
    adv[3] = 0x00
    adv[4] = 0x42
    adv[5:11] = pub_key_x[:6]
    return bytes(adv)


def _build_tile_payload(pub_key_x: bytes) -> bytes:
    adv = bytearray(21)
    adv[0] = 0x14
    adv[1] = 0xFF
    adv[2] = 0xE0
    adv[3] = 0x05
    adv[4:10] = pub_key_x[:6]
    return bytes(adv)


def _mac_from_key(pub_key_x: bytes) -> str:
    mac_bytes = bytearray(pub_key_x[:6])
    mac_bytes[0] |= 0xC0
    return ":".join(f"{b:02X}" for b in mac_bytes)


def _generate_keypair() -> tuple[bytes, bytes]:
    from cryptography.hazmat.backends import default_backend
    from cryptography.hazmat.primitives.asymmetric import ec
    private_key = ec.generate_private_key(ec.SECP224R1(), default_backend())
    pub_x = private_key.public_key().public_numbers().x.to_bytes(28, byteorder="big")
    priv_bytes = private_key.private_numbers().private_value.to_bytes(28, byteorder="big")
    return priv_bytes, pub_x


_TAG_TYPES  = [_TAG_APPLE, _TAG_SAMSUNG, _TAG_TILE]
_INTERVALS  = [1, 2, 5, 10]
_TX_POWERS  = [0, -4, -8, -12]
_TX_LABELS  = ["+0 dBm", "-4 dBm", "-8 dBm", "-12 dBm"]


@flint_tool
class FindMyBeaconTool(FormScreenBase):
    id       = "findmy_beacon"
    name     = "FindMy Beacon"
    category = "Bluetooth"
    icon     = chr(0xF3C5)
    help_text = """\
Broadcasts an Apple FindMy advertisement packet to appear as a lost device.

# Controls
OK / TAB   Toggle beacon on / off
◄ ►        Change setting
▲▼         Navigate rows
BACK       Exit
"""

    cli_params: list[ParamDef] = [
        ParamDef(key="tag_type", label="Tag Type", type="enum",
                  default=_TAG_APPLE, choices=list(_TAG_TYPES)),
        ParamDef(key="interval_idx", label="Interval", type="enum",
                  default="2s", choices=["1s", "2s", "5s", "10s"]),
        ParamDef(key="tx_idx", label="TX Power", type="enum",
                  default="+0 dBm", choices=list(_TX_LABELS)),
    ]

    def __init__(self) -> None:
        rows = [
            FormRow("tag_type",     "TAG TYPE", "enum",     _TAG_APPLE,  choices=list(_TAG_TYPES)),
            FormRow("interval_idx", "INTERVAL", "enum",     "2s",        choices=["1s", "2s", "5s", "10s"]),
            FormRow("tx_idx",       "TX POWER", "enum",     "+0 dBm",    choices=list(_TX_LABELS)),
            FormRow("mac",          "MAC",       "readonly", "GENERATING..."),
        ]
        super().__init__("FINDMY BEACON", rows, button_label=None)
        self._lock = threading.Lock()
        self._pub_key_x: bytes | None = None
        self._error: str | None = None
        self._ctx: Any = None

    # --- compat properties (tests access these directly) ---------------------

    @property
    def _cursor(self) -> int:
        return self._index

    @_cursor.setter
    def _cursor(self, v: int) -> None:
        self._index = v

    @property
    def _num_rows(self) -> int:
        return len(self._rows)

    @property
    def _tag_type_idx(self) -> int:
        tag = self.values.get("tag_type", _TAG_APPLE)
        try:
            return _TAG_TYPES.index(tag)
        except ValueError:
            return 0

    @_tag_type_idx.setter
    def _tag_type_idx(self, v: int) -> None:
        self.set_value("tag_type", _TAG_TYPES[v % len(_TAG_TYPES)])

    @property
    def _interval_idx(self) -> int:
        label = self.values.get("interval_idx", "2s")
        labels = ["1s", "2s", "5s", "10s"]
        try:
            return labels.index(label)
        except ValueError:
            return 1

    @_interval_idx.setter
    def _interval_idx(self, v: int) -> None:
        labels = ["1s", "2s", "5s", "10s"]
        self.set_value("interval_idx", labels[v % len(labels)])

    @property
    def _tx_idx(self) -> int:
        label = self.values.get("tx_idx", "+0 dBm")
        try:
            return _TX_LABELS.index(label)
        except ValueError:
            return 0

    @_tx_idx.setter
    def _tx_idx(self, v: int) -> None:
        self.set_value("tx_idx", _TX_LABELS[v % len(_TX_LABELS)])

    # --- tool contract -------------------------------------------------------

    def init(self, ctx: Any) -> None:
        self._ctx = ctx
        tag_idx      = int(ctx.hal.storage_get(None, "findmy_beacon", "tag_type")      or "0")
        interval_idx = int(ctx.hal.storage_get(None, "findmy_beacon", "interval_idx")  or "1")
        tx_idx       = int(ctx.hal.storage_get(None, "findmy_beacon", "tx_power_idx")  or "0")
        self._tag_type_idx  = tag_idx
        self._interval_idx  = interval_idx
        self._tx_idx        = tx_idx

        was_active = ctx.hal.storage_get(None, "findmy_beacon", "beacon_active") == "1"

        if was_active and not FINDMY_RUNTIME.active:
            threading.Thread(target=self._generate_key_and_resume, args=(ctx,), daemon=True).start()
        else:
            threading.Thread(target=self._generate_key, daemon=True).start()

        if hasattr(ctx, "status_icons") and isinstance(ctx.status_icons, list):
            if FINDMY_RUNTIME.active and self.icon not in ctx.status_icons:
                ctx.status_icons.append(self.icon)

    def deinit(self, ctx: Any) -> None:
        pass  # beacon outlives the tool screen by design

    def on_key(self, ctx: Any, key: str) -> str | tuple | None:  # type: ignore[override]
        if key in ("OK", "TAB"):
            self._toggle_beacon()
            return None
        if key in ("LEFT", "RIGHT") and self.at_row("mac"):
            self._regen_key()
            return None
        # LEFT/RIGHT on enum rows — persist after change
        prev_tag      = self._tag_type_idx
        prev_interval = self._interval_idx
        prev_tx       = self._tx_idx
        result = super().on_key(key)
        if self._tag_type_idx != prev_tag:
            ctx.hal.storage_set(None, "findmy_beacon", "tag_type", str(self._tag_type_idx))
        if self._interval_idx != prev_interval:
            ctx.hal.storage_set(None, "findmy_beacon", "interval_idx", str(self._interval_idx))
        if self._tx_idx != prev_tx:
            ctx.hal.storage_set(None, "findmy_beacon", "tx_power_idx", str(self._tx_idx))
        return result

    def render(self, c: ScaledDraw, img, theme: Any = None) -> None:
        super().render(c, img, theme)
        self._draw_status_badge(c, img)
        self._draw_hints_overlay(c, img)

    # --- key hints -----------------------------------------------------------

    def _key_hints(self) -> list[tuple[str, str]]:
        return [("OK", "Toggle"), ("◄ ►", "Change"), ("▲▼", "Move"), ("BACK", "Exit")]

    # --- internals -----------------------------------------------------------

    def _draw_status_badge(self, c: ScaledDraw, img) -> None:
        active = FINDMY_RUNTIME.active
        label = "ACTIVE" if active else "IDLE"
        variant = "success" if active else "muted"
        badge_w = len(label) * 6 + 8
        w = img.width
        draw_badge(img, (w - badge_w - 4, 3, w - 4, HEADER_H - 3), label, variant=variant)

    def _draw_hints_overlay(self, c: ScaledDraw, img) -> None:
        _t = Theme()
        font_xs = _default_font(_t.font_size_xs)
        h = img.height
        if self._error:
            c.text((4, h - HINT_H - 14), self._error[:48], font=font_xs, fill=ERROR)
        if self.at_row("mac"):
            c.text((4, h - HINT_H - 28), "◄ ► regen key", font=font_xs, fill=WARNING)

    def _generate_key(self) -> None:
        try:
            _, pub_x = _generate_keypair()
            with self._lock:
                self._pub_key_x = pub_x
                self.set_value("mac", _mac_from_key(pub_x))
            self._error = None
        except ImportError:
            self._error = "Missing dep: pip install cryptography"
            self.set_value("mac", "UNAVAILABLE")
        except Exception as e:
            self._error = f"keygen: {e}"
            self.set_value("mac", "ERROR")

    def _generate_key_and_resume(self, ctx: Any) -> None:
        try:
            _, pub_x = _generate_keypair()
            with self._lock:
                self._pub_key_x = pub_x
                self.set_value("mac", _mac_from_key(pub_x))
            mac, payload = self._build_beacon_for_tag(self._tag_type_idx)
            interval_ms = _INTERVALS[self._interval_idx] * 1000
            ctx.hal.bt_findmy_advertise(payload, mac, interval_ms)
            FINDMY_RUNTIME.mark_active()
            if hasattr(ctx, "status_icons") and isinstance(ctx.status_icons, list):
                if self.icon not in ctx.status_icons:
                    ctx.status_icons.append(self.icon)
            self._error = None
        except ImportError:
            self._error = "Missing dep: pip install cryptography"
            self.set_value("mac", "UNAVAILABLE")
        except Exception as e:
            self._error = str(e)

    def _regen_key(self) -> None:
        if FINDMY_RUNTIME.active and self._ctx is not None:
            try:
                self._ctx.hal.bt_findmy_stop()
                FINDMY_RUNTIME.mark_stopped()
            except Exception as e:
                self._error = str(e)
                return
            threading.Thread(target=self._generate_key_and_resume, args=(self._ctx,), daemon=True).start()
        else:
            threading.Thread(target=self._generate_key, daemon=True).start()

    def _toggle_beacon(self) -> None:
        if self._ctx is None:
            return
        if FINDMY_RUNTIME.active:
            try:
                self._ctx.hal.bt_findmy_stop()
                FINDMY_RUNTIME.mark_stopped()
                self._ctx.hal.storage_set(None, "findmy_beacon", "beacon_active", "0")
                if hasattr(self._ctx, "status_icons") and isinstance(self._ctx.status_icons, list):
                    if self.icon in self._ctx.status_icons:
                        self._ctx.status_icons.remove(self.icon)
            except Exception as e:
                self._error = str(e)
        else:
            with self._lock:
                if self._pub_key_x is None:
                    self._error = "key not ready"
                    return
            try:
                mac, payload = self._build_beacon_for_tag(self._tag_type_idx)
                interval_ms = _INTERVALS[self._interval_idx] * 1000
                self._ctx.hal.bt_findmy_advertise(payload, mac, interval_ms)
                FINDMY_RUNTIME.mark_active()
                self._ctx.hal.storage_set(None, "findmy_beacon", "beacon_active", "1")
                if hasattr(self._ctx, "status_icons") and isinstance(self._ctx.status_icons, list):
                    if self.icon not in self._ctx.status_icons:
                        self._ctx.status_icons.append(self.icon)
                self._error = None
            except Exception as e:
                self._error = str(e)

    def _build_beacon_for_tag(self, tag_idx: int) -> tuple[str, bytes]:
        with self._lock:
            if self._pub_key_x is None:
                raise RuntimeError("no public key yet")
            pub_x = self._pub_key_x
        tag = _TAG_TYPES[tag_idx % len(_TAG_TYPES)]
        if tag == _TAG_APPLE:
            payload = _build_apple_payload(pub_x)
        elif tag == _TAG_SAMSUNG:
            payload = _build_samsung_payload(pub_x)
        else:
            payload = _build_tile_payload(pub_x)
        mac = _mac_from_key(pub_x)
        return mac, payload

    # --- CLI support (Track 2) ------------------------------------------------

    def cli_run(
        self,
        ctx: Any,
        args: dict,
        emit: Callable[[dict], None],
        should_stop: Callable[[], bool],
    ) -> None:
        if FINDMY_RUNTIME.active:
            emit({"type": "line", "text": "findmy beacon is already running"})
            return

        self._ctx = ctx
        self.set_value("tag_type", str(args.get("tag_type", _TAG_APPLE)))
        self.set_value("interval_idx", str(args.get("interval_idx", "2s")))
        self.set_value("tx_idx", str(args.get("tx_idx", "+0 dBm")))

        if self._pub_key_x is None:
            self._generate_key()
        if self._pub_key_x is None:
            emit({"type": "line", "text": f"error: {self._error}"})
            return

        self._toggle_beacon()
        if not FINDMY_RUNTIME.active:
            emit({"type": "line", "text": f"error: {self._error}"})
            return

        emit({"type": "line",
              "text": f"beacon started: tag={self.values['tag_type']} mac={self.values.get('mac')}"})

        while FINDMY_RUNTIME.active and not should_stop():
            time.sleep(0.5)

        if FINDMY_RUNTIME.active:
            self._toggle_beacon()

        emit({"type": "result", "data": {
            "mac": self.values.get("mac"),
            "tag_type": self.values.get("tag_type"),
            "active": FINDMY_RUNTIME.active,
        }})
