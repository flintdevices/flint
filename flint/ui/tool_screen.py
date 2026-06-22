from __future__ import annotations

import logging
import textwrap
from typing import Any, TYPE_CHECKING

from pixie.tokens import BG_PRIMARY, BG_ELEVATED, ERROR, TEXT_SECONDARY, TEXT_MUTED, TEXT_SIZE, CYAN_500, STONE_400, STONE_700, TEXT_PRIMARY
from pixie.font import load_font
from pixie.key_hints import HINT_H
from pixie.widgets.info_panel import InfoPanel, Rect

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget
    from flint.core.context import FlintContext
    from flint.core.tool import FlintTool

_log = logging.getLogger(__name__)

_F1_KEYS = {"KEY1", "F1"}   # both spellings resolve to the help action

_F1_BADGE_PAD_X = 3
_F1_BADGE_PAD_Y = 1


def _render_f1_badge(draw: Any, img: "Image.Image") -> None:
    """Draw a small F1=Help badge at the far right of the hint bar."""
    w, h = img.width, img.height
    font = load_font(TEXT_SIZE["xs"])
    key_label = "F1"
    action_label = "Help"
    # Measure text widths via a PIL draw object
    from PIL import ImageDraw as _PilDraw
    _m = _PilDraw.Draw(img)
    try:
        kw = int(_m.textlength(key_label, font=font))
        lw = int(_m.textlength(action_label, font=font))
    except Exception:
        kw = len(key_label) * 5
        lw = len(action_label) * 5
    divider_pad = 2
    btn_w = _F1_BADGE_PAD_X + kw + divider_pad + 1 + divider_pad + lw + _F1_BADGE_PAD_X
    btn_h = HINT_H - 1
    y0 = h - HINT_H + 1
    y1 = y0 + btn_h - 1
    x1 = w - 3
    x0 = x1 - btn_w
    draw.rectangle([(x0, y0), (x1, y1)], fill=BG_ELEVATED)
    draw.rectangle([(x0, y0), (x1, y1)], outline=STONE_700, width=1)
    text_y = y0 + (btn_h - TEXT_SIZE["xs"]) // 2
    draw.text((x0 + _F1_BADGE_PAD_X, text_y), key_label, fill=TEXT_MUTED, font=font)
    divider_x = x0 + _F1_BADGE_PAD_X + kw + divider_pad
    draw.line([(divider_x, y0 + 1), (divider_x, y1 - 1)], fill=STONE_700, width=1)
    draw.text((divider_x + divider_pad, text_y), action_label, fill=TEXT_PRIMARY, font=font)


def _render_error(
    draw: "RenderTarget",
    img: "Image.Image",
    tool_name: str,
    exc: Exception,
) -> None:
    w, h = img.size
    draw.rectangle([(0, 0), (w, h)], fill=BG_PRIMARY)
    font_lg = load_font(TEXT_SIZE["lg"])
    font_sm = load_font(TEXT_SIZE["sm"])
    draw.text((w // 2, h // 2 - 20), "! Tool Error", fill=ERROR, font=font_lg, anchor="mm")
    draw.text((w // 2, h // 2), tool_name, fill=TEXT_SECONDARY, font=font_sm, anchor="mm")
    msg = str(exc)[:48]
    draw.text((w // 2, h // 2 + 16), msg, fill=TEXT_MUTED, font=font_sm, anchor="mm")


def _make_text_painter(text: str) -> "Any":
    """Return an InfoPanel painter that renders help_text with heading support."""
    lines = text.splitlines()
    line_h = TEXT_SIZE["sm"] + 3

    def painter(draw: "RenderTarget", img: "Image.Image", rect: Rect) -> int:
        font_sm = load_font(TEXT_SIZE["sm"])
        x0, y0, x1, _ = rect
        max_w = x1 - x0
        y = y0
        for raw in lines:
            if raw.startswith("#"):
                heading = raw.lstrip("#").strip()
                draw.text((x0, y), heading, fill=CYAN_500, font=font_sm)
                y += line_h
            else:
                wrapped = textwrap.wrap(raw, width=max(1, max_w // (TEXT_SIZE["sm"] - 2))) if raw.strip() else [""]
                for wline in wrapped:
                    draw.text((x0, y), wline, fill=STONE_400, font=font_sm)
                    y += line_h
        return y - y0  # total content height

    return painter


class ToolScreen:
    def __init__(self, tool: "FlintTool", ctx: "FlintContext") -> None:
        self._tool = tool
        self._ctx = ctx
        self._error: Exception | None = None
        self._help_panel: InfoPanel | None = None
        ctx.tool_id = tool.id
        try:
            tool.init(ctx)
        except Exception as exc:
            _log.exception("tool %s init raised", tool.id)
            self._error = exc

    @property
    def module_name(self) -> str:
        return self._tool.name

    def render(self, draw: Any, img: "Image.Image", theme: Any = None) -> None:
        if self._error is not None:
            _render_error(draw, img, self._tool.name, self._error)
            return
        try:
            self._tool.render(draw, img, theme)
        except Exception as exc:
            _log.exception("tool %s render raised", self._tool.id)
            self._error = exc
            _render_error(draw, img, self._tool.name, exc)
            return

        # Inject F1=Help badge in the bottom-right of the hint bar when tool
        # has help content and the panel is not already open.
        has_help = bool(
            getattr(self._tool, "help_text", None)
            or getattr(self._tool, "help_painter", None)
        )
        if has_help and not (self._help_panel and self._help_panel.active):
            _render_f1_badge(draw, img)

        if self._help_panel and self._help_panel.active:
            self._help_panel.render(draw, img, theme)

    def is_text_editing(self) -> bool:
        fn = getattr(self._tool, "is_text_editing", None)
        if callable(fn):
            return bool(fn(self._ctx))
        return False

    def on_key(self, key: str) -> str | None:
        # Route all keys to the help panel while it is active
        if self._help_panel and self._help_panel.active:
            self._help_panel.on_key(key)
            return None

        # F1 / KEY1 is universally reserved for help
        if key in _F1_KEYS:
            painter = getattr(self._tool, "help_painter", None)
            text = getattr(self._tool, "help_text", None)
            if painter or text:
                self._help_panel = InfoPanel(
                    title=self._tool.name.upper(),
                    painter=painter if painter else _make_text_painter(text or ""),
                )
            return None  # consume F1 always

        on_key = getattr(self._tool, "on_key", None)
        if callable(on_key):
            try:
                return on_key(self._ctx, key)
            except Exception:
                _log.exception("tool %s on_key raised", self._tool.id)
                return "BACK"
        return None

    def destroy(self) -> None:
        self._tool.deinit(self._ctx)
        self._ctx.tool_id = ""
