import re
import struct
import threading
import time
from pathlib import Path
from typing import Any

from PIL import Image

from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw
from flint.display.theme import (
    BG_SECONDARY,
    CYAN_500,
    ERROR,
    STONE_700,
    SUCCESS,
    TEXT_MUTED,
    TEXT_PRIMARY,
    WARNING,
    load_font,
)
from flint.ui.key_hints import render_key_hints
from flint.ui.theme import Theme

_HEADER_H = 18
_PAD_X = 4
_PAD_Y = 4
_ROW_H = 14
_BAR_H = 6
_GAP_S = 0.205  # 205 ms between codes, matching Bruce

_DATA_DIR = Path(__file__).parent / "data"
_REGION_FILE = _DATA_DIR / "tvbgone.ir"
_BRANDS_FILE = _DATA_DIR / "tvbgone_brands.ir"

_MODES = ("FULL", "NA", "EU", "BRAND")


# ---------------------------------------------------------------------------
# IR file parser
# ---------------------------------------------------------------------------

def _parse_ir_file(path: Path) -> list[dict[str, Any]]:
    codes: list[dict[str, Any]] = []
    current: dict[str, Any] = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if ":" not in line:
            continue
        key, _, val = line.partition(":")
        key = key.strip()
        val = val.strip()
        if key == "name":
            if current:
                entry = _finalise(current)
                if entry:
                    codes.append(entry)
            current = {"name": val}
        elif key in ("type", "protocol", "address", "command", "frequency", "duty_cycle"):
            current[key] = val
        elif key == "data":
            current["data"] = val
    if current:
        entry = _finalise(current)
        if entry:
            codes.append(entry)
    return codes


def _finalise(c: dict[str, Any]) -> dict[str, Any] | None:
    if c.get("type") == "raw":
        try:
            timings = [int(x) for x in c["data"].split()]
        except (KeyError, ValueError):
            return None
        freq = int(float(c.get("frequency", "38000")))
        return {"name": c.get("name", "?"), "freq": freq, "data": _timings_to_bytes(timings)}
    if c.get("type") == "parsed":
        return _encode_parsed(c)
    return None


def _timings_to_bytes(timings: list[int]) -> bytes:
    out = bytearray()
    for t in timings:
        out += struct.pack(">H", min(t, 65535))
    return bytes(out)


def _encode_parsed(c: dict[str, Any]) -> dict[str, Any] | None:
    protocol = c.get("protocol", "").upper()
    try:
        addr = int(c["address"].split()[0], 16)
        cmd = int(c["command"].split()[0], 16)
    except (KeyError, ValueError, IndexError):
        return None

    if protocol == "NEC":
        timings = _encode_nec(addr, cmd)
        freq = 38000
    elif protocol in ("NECEXT", "NECext"):
        addr2 = int(c["address"].split()[1], 16) if len(c["address"].split()) > 1 else 0
        timings = _encode_nec_ext(addr, addr2, cmd)
        freq = 38000
    elif protocol == "SAMSUNG32":
        timings = _encode_samsung32(addr, cmd)
        freq = 38000
    elif protocol == "RC5":
        timings = _encode_rc5(addr, cmd)
        freq = 36000
    elif protocol == "RC6":
        timings = _encode_rc6(addr, cmd)
        freq = 36000
    elif protocol == "SIRC":
        timings = _encode_sirc(addr, cmd)
        freq = 40000
    else:
        return None

    return {"name": c.get("name", "?"), "freq": freq, "data": _timings_to_bytes(timings)}


def _encode_nec(addr: int, cmd: int) -> list[int]:
    bits = _nec_bits(addr, addr ^ 0xFF, cmd, cmd ^ 0xFF)
    return [9000, 4500] + bits + [562]


def _encode_nec_ext(addr: int, addr_hi: int, cmd: int) -> list[int]:
    bits = _nec_bits(addr, addr_hi, cmd, cmd ^ 0xFF)
    return [9000, 4500] + bits + [562]


def _nec_bits(b0: int, b1: int, b2: int, b3: int) -> list[int]:
    out: list[int] = []
    for byte in (b0, b1, b2, b3):
        for i in range(8):
            if (byte >> i) & 1:
                out += [562, 1688]
            else:
                out += [562, 562]
    return out


def _encode_samsung32(addr: int, cmd: int) -> list[int]:
    bits: list[int] = []
    for byte in (addr, addr, cmd, cmd ^ 0xFF):
        for i in range(8):
            if (byte >> i) & 1:
                bits += [550, 1650]
            else:
                bits += [550, 550]
    return [4500, 4500] + bits + [550]


def _encode_rc5(addr: int, cmd: int) -> list[int]:
    unit = 889
    bits = [1, 1, 0]
    for i in range(4, -1, -1):
        bits.append((addr >> i) & 1)
    for i in range(5, -1, -1):
        bits.append((cmd >> i) & 1)
    return _manchester(bits, unit)


def _encode_rc6(addr: int, cmd: int) -> list[int]:
    unit = 444
    leader = [2666, 889]
    bits = [1] + [0, 0, 0] + [0]
    bits += [(addr >> (7 - i)) & 1 for i in range(8)]
    bits += [(cmd >> (7 - i)) & 1 for i in range(8)]
    return leader + _manchester(bits, unit)


def _manchester(bits: list[int], unit: int) -> list[int]:
    timings: list[int] = []
    for b in bits:
        if b:
            timings += [unit, unit]
        else:
            timings += [unit, unit]
    return timings


def _encode_sirc(addr: int, cmd: int) -> list[int]:
    start = [2400, 600]
    bits: list[int] = []
    for i in range(6, -1, -1):
        bits += [1200, 600] if (cmd >> i) & 1 else [600, 600]
    for i in range(4, -1, -1):
        bits += [1200, 600] if (addr >> i) & 1 else [600, 600]
    return start + bits


# ---------------------------------------------------------------------------
# Brand index builder
# ---------------------------------------------------------------------------

_BRAND_SLUG_RE = re.compile(r"^(.+)_(\d{3})$")


def _build_brand_index(codes: list[dict]) -> dict[str, list[dict]]:
    """Group codes by brand slug extracted from name field."""
    index: dict[str, list[dict]] = {}
    for code in codes:
        m = _BRAND_SLUG_RE.match(code.get("name", ""))
        brand = m.group(1) if m else "unknown"
        index.setdefault(brand, []).append(code)
    return index


def _brand_display(slug: str) -> str:
    return slug.replace("_", " ")


# ---------------------------------------------------------------------------
# Data loading (once at module level)
# ---------------------------------------------------------------------------

_region_codes: list[dict] = _parse_ir_file(_REGION_FILE)
_brand_codes: list[dict] = _parse_ir_file(_BRANDS_FILE)
_brand_index: dict[str, list[dict]] = _build_brand_index(_brand_codes)
_brand_list: list[str] = sorted(_brand_index.keys(), key=str.lower)

_MODE_COUNTS = {
    "FULL": len(_region_codes),
    "NA": sum(1 for c in _region_codes if c["name"].startswith("NA_")),
    "EU": sum(1 for c in _region_codes if c["name"].startswith("EU_")),
    "BRAND": len(_brand_codes),
}


def _codes_for_mode(mode: str, brand_slug: str) -> list[dict]:
    if mode == "FULL":
        return _region_codes
    if mode == "NA":
        return [c for c in _region_codes if c["name"].startswith("NA_")]
    if mode == "EU":
        return [c for c in _region_codes if c["name"].startswith("EU_")]
    if mode == "BRAND":
        return _brand_index.get(brand_slug, [])
    return _region_codes


# ---------------------------------------------------------------------------
# Tool
# ---------------------------------------------------------------------------

@flint_tool
class TvBGoneTool:
    id = "tvbgone"
    name = "TV-B-Gone"
    category = "IR"
    icon = ""

    def __init__(self) -> None:
        self._mode_idx: int = 0          # index into _MODES
        self._brand_idx: int = 0         # index into _brand_list
        self._state: str = "idle"        # idle | running | paused | done | error
        self._index: int = 0
        self._total: int = 0
        self._cur_name: str = ""
        self._error: str | None = None
        self._cancelled: bool = False
        self._ctx: Any = None

    def init(self, ctx: Any) -> None:
        self._ctx = ctx
        self._state = "idle"
        self._index = 0
        self._total = 0
        self._cur_name = ""
        self._error = None
        self._cancelled = False

    def deinit(self, ctx: Any) -> None:
        self._cancelled = True
        self._state = "idle"

    # --- navigation helpers ---

    @property
    def _mode(self) -> str:
        return _MODES[self._mode_idx]

    @property
    def _brand_slug(self) -> str:
        if not _brand_list:
            return ""
        return _brand_list[self._brand_idx % len(_brand_list)]

    def _start(self) -> None:
        codes = _codes_for_mode(self._mode, self._brand_slug)
        if not codes:
            self._error = "No codes for selection"
            self._state = "error"
            return
        self._total = len(codes)
        self._index = 0
        self._cancelled = False
        self._error = None
        self._state = "running"
        threading.Thread(target=self._worker, args=(codes,), daemon=True).start()

    def _worker(self, codes: list[dict]) -> None:
        for i, code in enumerate(codes):
            if self._cancelled:
                break
            while self._state == "paused" and not self._cancelled:
                time.sleep(0.05)
            if self._cancelled:
                break
            self._index = i
            self._cur_name = code["name"]
            try:
                self._ctx.hal.ir_send(code["data"], code["freq"])
            except Exception as e:
                self._error = str(e)
                self._state = "error"
                return
            time.sleep(_GAP_S)
        if not self._cancelled and self._state != "error":
            self._state = "done"

    # --- input ---

    def on_key(self, ctx: Any, key: str) -> None:
        if self._state == "idle":
            if key == "LEFT":
                self._mode_idx = (self._mode_idx - 1) % len(_MODES)
            elif key == "RIGHT":
                self._mode_idx = (self._mode_idx + 1) % len(_MODES)
            elif key == "UP" and self._mode == "BRAND" and _brand_list:
                self._brand_idx = (self._brand_idx - 1) % len(_brand_list)
            elif key == "DOWN" and self._mode == "BRAND" and _brand_list:
                self._brand_idx = (self._brand_idx + 1) % len(_brand_list)
            elif key in ("OK", "KEY1", "TAB"):
                self._start()
            elif key == "BACK":
                pass  # shell handles navigation out

        elif self._state in ("running", "paused"):
            if key in ("OK", "KEY1", "TAB"):
                self._state = "paused" if self._state == "running" else "running"
            elif key == "BACK":
                self._cancelled = True
                self._state = "idle"

        elif self._state in ("done", "error"):
            if key in ("OK", "KEY1", "TAB"):
                self._state = "idle"
                self._index = 0
                self._error = None
            elif key == "BACK":
                self._state = "idle"
                self._index = 0
                self._error = None

    # --- render ---

    def render(self, draw: ScaledDraw, img: Image.Image, theme: Any = None) -> None:
        t = theme or Theme()
        w, h = img.width, img.height
        font_sm = load_font("sm")
        font_xs = load_font("xs")

        # Background
        draw.rectangle([(0, 0), (w, h)], fill=t.bg if hasattr(t, "bg") else (7, 8, 16))

        # Header bar
        draw.rectangle([(0, 0), (w, _HEADER_H)], fill=BG_SECONDARY)
        draw.text((_PAD_X, 4), "TV-B-GONE", fill=TEXT_PRIMARY, font=font_sm)

        if self._state == "idle":
            self._render_idle(draw, img, t, w, h, font_sm, font_xs)
        elif self._state in ("running", "paused"):
            self._render_running(draw, img, t, w, h, font_sm, font_xs)
        elif self._state == "done":
            self._render_done(draw, img, t, w, h, font_sm, font_xs)
        elif self._state == "error":
            self._render_error(draw, img, t, w, h, font_sm, font_xs)

    def _render_idle(
        self,
        draw: ScaledDraw,
        img: Image.Image,
        t: Any,
        w: int,
        h: int,
        font_sm: Any,
        font_xs: Any,
    ) -> None:
        draw.line([(0, _HEADER_H), (w, _HEADER_H)], fill=STONE_700)
        y = _HEADER_H + _PAD_Y + 4

        # Mode selector row
        draw.text((_PAD_X, y), "Mode", fill=TEXT_MUTED, font=font_xs)
        mode_label = f"◄ {self._mode} ►"
        draw.text((_PAD_X + 48, y), mode_label, fill=CYAN_500, font=font_sm)
        y += _ROW_H + 2

        # Mode description line
        if self._mode == "FULL":
            desc = f"All {_MODE_COUNTS['FULL']} codes  (NA+EU)"
        elif self._mode == "NA":
            desc = f"{_MODE_COUNTS['NA']} codes  (North America / Asia)"
        elif self._mode == "EU":
            desc = f"{_MODE_COUNTS['EU']} codes  (Europe / Middle East)"
        elif self._mode == "BRAND":
            desc = f"{len(_brand_list)} brands available"
        else:
            desc = ""
        draw.text((_PAD_X, y), desc, fill=TEXT_MUTED, font=font_xs)
        y += _ROW_H + 4

        # Brand selector (only in BRAND mode)
        if self._mode == "BRAND" and _brand_list:
            draw.line([(0, y - 2), (w, y - 2)], fill=STONE_700)
            draw.text((_PAD_X, y + 2), "Brand", fill=TEXT_MUTED, font=font_xs)
            slug = self._brand_slug
            brand_label = f"◄ {_brand_display(slug)} ►"
            draw.text((_PAD_X + 48, y + 2), brand_label, fill=TEXT_PRIMARY, font=font_sm)
            y += _ROW_H + 2
            count = len(_brand_index.get(slug, []))
            draw.text((_PAD_X, y), f"{count} power codes", fill=TEXT_MUTED, font=font_xs)
            y += _ROW_H

        render_key_hints(draw, img, [("OK", "Start"), ("←→", "Mode"), ("BACK", "Exit")])

    def _render_running(
        self,
        draw: ScaledDraw,
        img: Image.Image,
        t: Any,
        w: int,
        h: int,
        font_sm: Any,
        font_xs: Any,
    ) -> None:
        is_paused = self._state == "paused"
        status_txt = "PAUSED" if is_paused else "SENDING"
        status_color = WARNING if is_paused else CYAN_500

        # Status in header
        draw.text((w - 70, 4), status_txt, fill=status_color, font=font_sm)
        draw.line([(0, _HEADER_H), (w, _HEADER_H)], fill=STONE_700)

        y = _HEADER_H + _PAD_Y + 4

        # Mode / brand info
        if self._mode == "BRAND":
            info = f"Brand: {_brand_display(self._brand_slug)}"
        else:
            info = f"Mode: {self._mode}"
        draw.text((_PAD_X, y), info, fill=TEXT_MUTED, font=font_xs)
        y += _ROW_H

        # Code count and percent
        pct = int((self._index / max(self._total, 1)) * 100)
        draw.text((_PAD_X, y), f"Code {self._index + 1}/{self._total}", fill=TEXT_PRIMARY, font=font_sm)
        pct_str = f"{pct}%"
        pct_x = w - _PAD_X - draw.textlength(pct_str, font=font_sm)
        draw.text((pct_x, y), pct_str, fill=TEXT_MUTED, font=font_xs)
        y += _ROW_H + 2

        # Current code name
        draw.text((_PAD_X, y), self._cur_name[:36], fill=TEXT_MUTED, font=font_xs)
        y += _ROW_H + 4

        # Progress bar
        bar_x = _PAD_X
        bar_w = w - _PAD_X * 2
        draw.rectangle([bar_x, y, bar_x + bar_w, y + _BAR_H], fill=STONE_700)
        fill_w = int(bar_w * pct / 100)
        if fill_w > 0:
            draw.rectangle([bar_x, y, bar_x + fill_w, y + _BAR_H], fill=CYAN_500)

        pause_label = "Resume" if is_paused else "Pause"
        render_key_hints(draw, img, [("OK", pause_label), ("BACK", "Cancel")])

    def _render_done(
        self,
        draw: ScaledDraw,
        img: Image.Image,
        t: Any,
        w: int,
        h: int,
        font_sm: Any,
        font_xs: Any,
    ) -> None:
        draw.text((w - 52, 4), "DONE", fill=SUCCESS, font=font_sm)
        draw.line([(0, _HEADER_H), (w, _HEADER_H)], fill=STONE_700)
        y = _HEADER_H + _PAD_Y + 12
        draw.text((_PAD_X, y), "ALL CODES SENT", fill=SUCCESS, font=font_sm)
        y += _ROW_H + 4
        if self._mode == "BRAND":
            summary = f"{self._total} codes  ({_brand_display(self._brand_slug)})"
        else:
            summary = f"{self._total} codes  (Mode: {self._mode})"
        draw.text((_PAD_X, y), summary, fill=TEXT_MUTED, font=font_xs)
        render_key_hints(draw, img, [("OK", "Run Again"), ("BACK", "Exit")])

    def _render_error(
        self,
        draw: ScaledDraw,
        img: Image.Image,
        t: Any,
        w: int,
        h: int,
        font_sm: Any,
        font_xs: Any,
    ) -> None:
        draw.text((w - 52, 4), "ERROR", fill=ERROR, font=font_sm)
        draw.line([(0, _HEADER_H), (w, _HEADER_H)], fill=STONE_700)
        y = _HEADER_H + _PAD_Y + 12
        msg = (self._error or "Unknown error")[:36]
        draw.text((_PAD_X, y), msg, fill=ERROR, font=font_sm)
        render_key_hints(draw, img, [("OK", "Retry"), ("BACK", "Exit")])
