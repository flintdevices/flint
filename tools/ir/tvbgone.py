import re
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
    VOID,
    WARNING,
    load_font,
)
from flint.ui.focus import FocusRing
from flint.ui.key_hints import render_key_hints
from flint.ui.theme import Theme
from flint.ui.widgets import SelectField
from tools.ir._parser import parse_ir_file

_HEADER_H = 18
_PAD_X = 4
_PAD_Y = 4
_ROW_H = 14
_BAR_H = 6
_GAP_S = 0.205  # 205 ms between codes, matching Bruce

_DATA_DIR = Path(__file__).parent / "data"
_REGION_FILE = _DATA_DIR / "tvbgone.ir"
_BRANDS_FILE = _DATA_DIR / "tvbgone_brands.ir"

_REGIONS = ("ALL", "NA", "EU")
_FOCUS_REGION = 0
_FOCUS_BRAND = 1

# ---------------------------------------------------------------------------
# Brand index builder
# ---------------------------------------------------------------------------

_BRAND_SLUG_RE = re.compile(r"^(.+)_(\d{3})$")


def _build_brand_index(codes: list[dict]) -> dict[str, list[dict]]:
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

_region_codes: list[dict] = parse_ir_file(_REGION_FILE)
_brand_codes: list[dict] = parse_ir_file(_BRANDS_FILE)
_brand_index: dict[str, list[dict]] = _build_brand_index(_brand_codes)
_brand_list: list[str] = sorted(_brand_index.keys(), key=str.lower)

_REGION_COUNTS = {
    "ALL": len(_region_codes),
    "NA": sum(1 for c in _region_codes if c["name"].startswith("NA_")),
    "EU": sum(1 for c in _region_codes if c["name"].startswith("EU_")),
}


def _codes_for_region(region: str) -> list[dict]:
    if region == "NA":
        return [c for c in _region_codes if c["name"].startswith("NA_")]
    if region == "EU":
        return [c for c in _region_codes if c["name"].startswith("EU_")]
    return _region_codes


def _codes_for_brand(brand_slug: str) -> list[dict]:
    return _brand_index.get(brand_slug, [])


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
        self._region_sel = SelectField("Region", list(_REGIONS), _REGIONS[0])
        self._brand_sel = SelectField("Brand", _brand_list, _brand_list[0] if _brand_list else "")
        self._focus = FocusRing(2, _FOCUS_REGION)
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

    @property
    def _brand_slug(self) -> str:
        return self._brand_sel.value

    def _start(self) -> None:
        if self._focus.index == _FOCUS_BRAND:
            codes = _codes_for_brand(self._brand_slug)
        else:
            codes = _codes_for_region(self._region_sel.value)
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
            if key in ("UP", "DOWN"):
                self._focus.wrap(key)
            elif key in ("LEFT", "RIGHT") or (len(key) == 1 and key.isalpha()):
                if self._focus.is_focused(_FOCUS_REGION):
                    self._region_sel.on_key(key)
                elif self._focus.is_focused(_FOCUS_BRAND) and _brand_list:
                    self._brand_sel.on_key(key)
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

        draw.rectangle([(0, 0), (w, h)], fill=t.bg if hasattr(t, "bg") else VOID)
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
        field_h = _ROW_H + 2

        self._region_sel.render(
            draw, img,
            (_PAD_X, y, w - _PAD_X * 2, field_h),
            focused=self._focus.is_focused(_FOCUS_REGION),
            accent=t.accent, muted=t.muted,
        )
        y += field_h + 2

        region = self._region_sel.value
        if region == "ALL":
            desc = f"{_REGION_COUNTS['ALL']} codes  (NA + EU)"
        elif region == "NA":
            desc = f"{_REGION_COUNTS['NA']} codes  (North America / Asia)"
        else:
            desc = f"{_REGION_COUNTS['EU']} codes  (Europe / Middle East)"
        draw.text((_PAD_X, y), desc, fill=TEXT_MUTED, font=font_xs)
        y += _ROW_H + 6

        draw.line([(0, y), (w, y)], fill=STONE_700)
        y += 4

        self._brand_sel.render(
            draw, img,
            (_PAD_X, y, w - _PAD_X * 2, field_h),
            focused=self._focus.is_focused(_FOCUS_BRAND),
            accent=t.accent, muted=t.muted,
        )
        y += field_h + 2

        count = len(_brand_index.get(self._brand_slug, []))
        draw.text((_PAD_X, y), f"{count} power codes", fill=TEXT_MUTED, font=font_xs)

        render_key_hints(draw, img, [("OK", "Start"), ("▲▼", "Focus"), ("◄ ►", "Select"), ("BACK", "Exit")])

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

        draw.text((w - 70, 4), status_txt, fill=status_color, font=font_sm)
        draw.line([(0, _HEADER_H), (w, _HEADER_H)], fill=STONE_700)

        y = _HEADER_H + _PAD_Y + 4

        if self._focus.index == _FOCUS_BRAND:
            info = f"Brand: {_brand_display(self._brand_slug)}"
        else:
            info = f"Region: {self._region_sel.value}"
        draw.text((_PAD_X, y), info, fill=TEXT_MUTED, font=font_xs)
        y += _ROW_H

        pct = int((self._index / max(self._total, 1)) * 100)
        draw.text((_PAD_X, y), f"Code {self._index + 1}/{self._total}", fill=TEXT_PRIMARY, font=font_sm)
        pct_str = f"{pct}%"
        pct_x = w - _PAD_X - draw.textlength(pct_str, font=font_sm)
        draw.text((pct_x, y), pct_str, fill=TEXT_MUTED, font=font_xs)
        y += _ROW_H + 2

        draw.text((_PAD_X, y), self._cur_name[:36], fill=TEXT_MUTED, font=font_xs)
        y += _ROW_H + 4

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
        if self._focus.index == _FOCUS_BRAND:
            summary = f"{self._total} codes  ({_brand_display(self._brand_slug)})"
        else:
            summary = f"{self._total} codes  (Region: {self._region_sel.value})"
        draw.text((_PAD_X, y), summary, fill=TEXT_MUTED, font=font_xs)
        render_key_hints(draw, img, [("OK", "Again"), ("BACK", "Exit")])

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
