from __future__ import annotations

import threading
import time
from typing import Any, Callable


from flint.core.i18n import N_, tr
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import ERROR
from flint.ui.key_hints import HINT_H
from flint.ui.primitives import HEADER_H, draw_badge
from flint.ui.theme import Theme
from pixie.keys import KEY1, KEY2
from pixie.screens.form_screen_base import FormRow, FormScreenBase
from pixie.screens.param_screen import ParamDef
from pixie.layout import text_row_height
from pixie.tokens import SPACE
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

# Row 4 (STATUS)'s y — mirrors FormScreenBase's own content_top (HEADER_H +
# one pad unit). AppShell draws the global status bar *after* the tool
# renders (pixie/app_shell.py), painting over y < theme.status_bar_h (18px)
# — drawing the badge inside draw_tool_header's own HEADER_H strip (y 0..24,
# pixie/primitives.py) used to let it clip the badge almost entirely. The
# badge now lives in the scrollable content area instead (y >= HEADER_H),
# on its own readonly row, which the status bar never touches.
_STATUS_ROW_Y = HEADER_H + SPACE[1]


@flint_tool
class FindMyBeaconTool(FormScreenBase):
    id       = "findmy_beacon"
    name     = N_("FindMy Beacon")
    category = N_("Bluetooth")
    icon     = chr(0xF3C5)
    help_text = N_("""\
Broadcasts an Apple FindMy advertisement packet to appear as a lost device.

# Controls
OK / 4     Start / stop the beacon
5          New ID: generate a new MAC / key
◄ ►        Change setting
▲▼         Navigate rows
ESC        Exit
""")

    cli_params: list[ParamDef] = [
        ParamDef(key="tag_type", label=tr("Tag Type"), type="enum",
                  default=_TAG_APPLE, choices=list(_TAG_TYPES)),
        ParamDef(key="interval_idx", label=tr("Interval"), type="enum",
                  default="2s", choices=["1s", "2s", "5s", "10s"]),
    ]

    def __init__(self) -> None:
        rows = [
            FormRow("tag_type",     tr("TAG TYPE"), "enum",     _TAG_APPLE,  choices=list(_TAG_TYPES)),
            FormRow("interval_idx", tr("INTERVAL"), "enum",     "2s",        choices=["1s", "2s", "5s", "10s"]),
            FormRow("mac",          tr("MAC"),       "readonly", tr("GENERATING...")),
            # Value left blank — the ACTIVE/IDLE badge is painted over this
            # row by _draw_status_badge() instead of plain text, so it can
            # use color (and live in the content area, not the header).
            FormRow("status",       tr("STATUS"),    "readonly", ""),
        ]
        super().__init__(tr("FINDMY BEACON"), rows, button_label=None)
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

    # --- tool contract -------------------------------------------------------

    def init(self, ctx: Any) -> None:
        self._ctx = ctx
        tag_idx      = int(ctx.hal.storage_get(None, "findmy_beacon", "tag_type")      or "0")
        interval_idx = int(ctx.hal.storage_get(None, "findmy_beacon", "interval_idx")  or "1")
        self._tag_type_idx  = tag_idx
        self._interval_idx  = interval_idx

        was_active = ctx.hal.storage_get(None, "findmy_beacon", "beacon_active") == "1"

        if FINDMY_RUNTIME.active:
            # A beacon is already on the air (autostart or a previous screen
            # instance) — show the MAC that's actually broadcasting instead of
            # fabricating a new, unbroadcast one. The freshly generated key here
            # becomes the *next* identity, applied only once the beacon stops.
            self.set_value("mac", FINDMY_RUNTIME.mac or tr("ACTIVE"))
            threading.Thread(target=self._generate_next_key, daemon=True).start()
        elif was_active:
            threading.Thread(target=self._generate_key_and_resume, args=(ctx,), daemon=True).start()
        else:
            threading.Thread(target=self._generate_key, daemon=True).start()

        if hasattr(ctx, "status_icons") and isinstance(ctx.status_icons, list):
            if FINDMY_RUNTIME.active and self.icon not in ctx.status_icons:
                ctx.status_icons.append(self.icon)

    def deinit(self, ctx: Any) -> None:
        pass  # beacon outlives the tool screen by design

    def on_key(self, ctx: Any, key: str) -> str | tuple | None:  # type: ignore[override]
        # Slots (ADR-0022): 4 mirrors OK (Start/Stop), 5 = New ID. Generating
        # a new MAC used to hide behind ◄ ► on the MAC row.
        if key in ("OK", KEY1):
            self._toggle_beacon()
            return None
        if key == KEY2:
            self._regen_key()
            return None
        # LEFT/RIGHT on enum rows — persist after change
        prev_tag      = self._tag_type_idx
        prev_interval = self._interval_idx
        result = super().on_key(key)
        if self._tag_type_idx != prev_tag:
            ctx.hal.storage_set(None, "findmy_beacon", "tag_type", str(self._tag_type_idx))
        if self._interval_idx != prev_interval:
            ctx.hal.storage_set(None, "findmy_beacon", "interval_idx", str(self._interval_idx))
        return result

    def render(self, c: ScaledDraw, img, theme: Any = None) -> None:
        super().render(c, img, theme)
        self._draw_status_badge(c, img)
        self._draw_hints_overlay(c, img)

    # --- footer --------------------------------------------------------------

    def _action_labels(self) -> list[str] | None:
        return [tr("Stop") if FINDMY_RUNTIME.active else tr("Start"), tr("New ID")]   # keys 4, 5

    # --- internals -----------------------------------------------------------

    def _draw_status_badge(self, c: ScaledDraw, img) -> None:
        active = FINDMY_RUNTIME.active
        label = tr("ACTIVE") if active else tr("IDLE")
        variant = "success" if active else "muted"
        _t = Theme()
        # draw_badge defaults to font_size_xs internally — measure with the
        # same font instead of a flat "6px per char" guess (ADR-0020).
        badge_w = int(_default_font(_t.font_size_xs).getlength(label)) + 8
        row_h = text_row_height(_t.font_size_sm)
        badge_h = row_h - 4
        row_idx = next(i for i, r in enumerate(self._rows) if r.key == "status")
        y0 = _STATUS_ROW_Y + row_idx * row_h + 2
        w = img.width
        x1 = w - 4
        x0 = x1 - badge_w
        # draw= is required: without it draw_badge draws straight onto the
        # physical canvas in logical coordinates, which only looks right at
        # scale=1 — under the emulator's HiDPI scale (flint/config.py,
        # EMULATOR_SCALE=2) it lands at the wrong position/size.
        draw_badge(img, (x0, y0, x1, y0 + badge_h), label, draw=c, variant=variant)

    def _draw_hints_overlay(self, c: ScaledDraw, img) -> None:
        _t = Theme()
        font_xs = _default_font(_t.font_size_xs)
        h = img.height
        if self._error:
            c.text((4, h - HINT_H - 14), self._error[:48], font=font_xs, fill=ERROR)

    def _generate_key(self) -> None:
        try:
            _, pub_x = _generate_keypair()
            with self._lock:
                self._pub_key_x = pub_x
                self.set_value("mac", _mac_from_key(pub_x))
            self._error = None
        except ImportError:
            self._error = tr("Missing dep: pip install cryptography")
            self.set_value("mac", tr("UNAVAILABLE"))
        except Exception as e:
            self._error = f"keygen: {e}"
            self.set_value("mac", tr("ERROR"))

    def _generate_next_key(self) -> None:
        """Prepare the next identity in the background without touching the MAC row.

        Used on reattach to an already-broadcasting beacon: the MAC row must
        keep showing the live MAC (FINDMY_RUNTIME.mac) until the beacon is
        actually stopped, at which point this key becomes the next one used.
        """
        try:
            _, pub_x = _generate_keypair()
            with self._lock:
                self._pub_key_x = pub_x
            self._error = None
        except ImportError:
            self._error = tr("Missing dep: pip install cryptography")
        except Exception as e:
            self._error = f"keygen: {e}"

    def _generate_key_and_resume(self, ctx: Any) -> None:
        try:
            _, pub_x = _generate_keypair()
            with self._lock:
                self._pub_key_x = pub_x
                self.set_value("mac", _mac_from_key(pub_x))
            mac, payload = self._build_beacon_for_tag(self._tag_type_idx)
            interval_ms = _INTERVALS[self._interval_idx] * 1000
            FINDMY_RUNTIME.start(ctx.hal, payload, mac, interval_ms)
            if hasattr(ctx, "status_icons") and isinstance(ctx.status_icons, list):
                if self.icon not in ctx.status_icons:
                    ctx.status_icons.append(self.icon)
            self._error = None
        except ImportError:
            self._error = tr("Missing dep: pip install cryptography")
            self.set_value("mac", tr("UNAVAILABLE"))
        except Exception as e:
            self._error = str(e)

    def _regen_key(self) -> None:
        if FINDMY_RUNTIME.active and self._ctx is not None:
            try:
                FINDMY_RUNTIME.stop(self._ctx.hal)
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
                FINDMY_RUNTIME.stop(self._ctx.hal)
                self._ctx.hal.storage_set(None, "findmy_beacon", "beacon_active", "0")
                with self._lock:
                    if self._pub_key_x is not None:
                        self.set_value("mac", _mac_from_key(self._pub_key_x))
                if hasattr(self._ctx, "status_icons") and isinstance(self._ctx.status_icons, list):
                    if self.icon in self._ctx.status_icons:
                        self._ctx.status_icons.remove(self.icon)
                self._error = None
            except Exception as e:
                self._error = str(e)
        else:
            with self._lock:
                if self._pub_key_x is None:
                    self._error = tr("key not ready")
                    return
            try:
                mac, payload = self._build_beacon_for_tag(self._tag_type_idx)
                interval_ms = _INTERVALS[self._interval_idx] * 1000
                FINDMY_RUNTIME.start(self._ctx.hal, payload, mac, interval_ms)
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
