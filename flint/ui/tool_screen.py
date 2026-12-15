from __future__ import annotations

import inspect
import logging
import textwrap
from typing import Any, TYPE_CHECKING

from pixie.tokens import BG_PRIMARY, ERROR, TEXT_SECONDARY, TEXT_MUTED, TEXT_SIZE, CYAN_500, STONE_400
from pixie.font import load_font
from pixie.widgets.info_panel import InfoPanel, Rect
from flint.core.i18n import tr

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget
    from flint.core.context import FlintContext
    from flint.core.tool import FlintTool

_log = logging.getLogger(__name__)

# ADR-0022: Help is the bare `h` key (HELP token). fn+1 (F1) is kept as a
# harmless alias — it is no longer an action slot. KEY1 is action slot 1
# (physical key 4) and is forwarded to the tool like any other key.
_HELP_KEYS = {"HELP", "F1"}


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
    draw.text((w // 2, h // 2 - 20), tr("! Tool Error"), fill=ERROR, font=font_lg, anchor="mm")
    draw.text((w // 2, h // 2), tr(tool_name), fill=TEXT_SECONDARY, font=font_sm, anchor="mm")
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
        return tr(self._tool.name)

    def render(self, draw: Any, img: "Image.Image", theme: Any = None) -> None:
        if self._error is not None:
            _render_error(draw, img, self._tool.name, self._error)
            return
        help_panel_open = bool(self._help_panel and self._help_panel.active)
        try:
            self._tool.render(draw, img, theme)
        except Exception as exc:
            _log.exception("tool %s render raised", self._tool.id)
            self._error = exc
            _render_error(draw, img, self._tool.name, exc)
            return

        if help_panel_open:
            self._help_panel.render(draw, img, theme)  # type: ignore[union-attr]

    @property
    def has_help(self) -> bool:
        """True when the tool has help to show and the help panel is closed.

        AppShell reads this to draw the help marker in the status bar
        (ADR-0022) — Help no longer occupies a footer slot.
        """
        if self._error is not None:
            return False
        if self._help_panel and self._help_panel.active:
            return False
        return bool(
            getattr(self._tool, "help_text", None)
            or getattr(self._tool, "help_painter", None)
        )

    def is_text_editing(self) -> bool:
        fn = getattr(self._tool, "is_text_editing", None)
        if not callable(fn):
            return False
        # A flint tool implements is_text_editing(self, ctx), but a tool that
        # reuses a pixie Screen base (e.g. HwSettingsBase -> FormScreenBase)
        # inherits the ctx-less Screen signature is_text_editing(self). Call
        # with ctx only when the bound method actually accepts an argument, so
        # both contracts work through this adapter. (Signature is on the bound
        # method, so `self` is already excluded from the parameter count.)
        try:
            takes_ctx = len(inspect.signature(fn).parameters) >= 1
        except (TypeError, ValueError):
            takes_ctx = True
        return bool(fn(self._ctx) if takes_ctx else fn())

    def on_key(self, key: str) -> str | None:
        # Route all keys to the help panel while it is active
        if self._help_panel and self._help_panel.active:
            self._help_panel.on_key(key)
            return None

        # HELP (`h`) is universally reserved for help
        if key in _HELP_KEYS:
            painter = getattr(self._tool, "help_painter", None)
            text = getattr(self._tool, "help_text", None)
            if painter or text:
                self._help_panel = InfoPanel(
                    title=tr(self._tool.name).upper(),
                    painter=painter if painter else _make_text_painter(tr(text or "")),
                )
            return None  # consume HELP always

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
