from __future__ import annotations

import random
import time
from typing import TYPE_CHECKING

from flint.core.prefs import PrefsStore
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.ui.key_hints import render_key_hints
from flint.ui.mascot import load_mascot
from flint.ui.primitives import HEADER_H
from flint.ui.theme import Theme
from pixie.widgets.canvas import Canvas
from pixie.widgets.info_panel import InfoPanel

if TYPE_CHECKING:
    from flint.core.context import FlintContext
    from pixie.screen import Screen

_FALLBACK_MESSAGES = [
    "Ready to hack!",
    "Stay stealthy.",
    "All systems go.",
    "What will you break today?",
    "Keep it legal.",
]



@flint_tool
class HomeTool:
    id = "home"
    name = "Home"
    category = "System"
    icon = None
    hidden = True

    def __init__(self, menu_screen: "Screen") -> None:
        self._menu_screen = menu_screen
        self._mascot = None
        self._mascot_loaded = False
        self._shortcut_up: str = "settings"
        self._shortcut_down: str = "file_manager"
        self._shortcut_left: str = "codegotchi"
        self._shortcut_right: str = "sysmon"
        self._help_panel: InfoPanel | None = None
        self._fallback_msg: str = random.choice(_FALLBACK_MESSAGES)

    def init(self, ctx: "FlintContext") -> None:
        prefs = PrefsStore.load()
        self._shortcut_up = prefs.shortcut_up
        self._shortcut_down = prefs.shortcut_down
        self._shortcut_left = prefs.shortcut_left
        self._shortcut_right = prefs.shortcut_right
        self._mascot = None  # loaded lazily on first render
        self._help_panel = None
        self._mascot_loaded = False

    def deinit(self, ctx: "FlintContext") -> None:
        self._mascot = None
        self._mascot_loaded = False
        self._help_panel = None

    def _tool_name(self, ctx: "FlintContext", tool_id: str) -> str:
        try:
            tool = ctx.registry.get(tool_id)  # type: ignore[union-attr]
            if tool:
                return tool.name
        except Exception:
            pass
        return "—"

    def _push_shortcut(self, ctx: "FlintContext", tool_id: str) -> None:
        try:
            tool = ctx.registry.get(tool_id)  # type: ignore[union-attr]
            if tool is None:
                return
            from flint.ui.tool_screen import ToolScreen
            ctx.nav.push(ToolScreen(tool, ctx))  # type: ignore[union-attr]
        except Exception:
            pass

    def on_key(self, ctx: "FlintContext", key: str) -> str | None:
        if self._help_panel and self._help_panel.active:
            self._help_panel.on_key(key)
            return None

        if key == "OK":
            ctx.nav.push(self._menu_screen)  # type: ignore[union-attr]
            return None
        if key == "TAB":
            self._help_panel = InfoPanel(
                title="D-PAD SHORTCUTS",
                painter=lambda c, img, rect: self._paint_help(c, img, rect, ctx),
            )
            return None
        if key == "UP":
            self._push_shortcut(ctx, self._shortcut_up)
            return None
        if key == "DOWN":
            self._push_shortcut(ctx, self._shortcut_down)
            return None
        if key == "LEFT":
            self._push_shortcut(ctx, self._shortcut_left)
            return None
        if key == "RIGHT":
            self._push_shortcut(ctx, self._shortcut_right)
            return None
        if key == "BACK":
            return None
        if key == "LONG_BACK":
            return "QUIT"
        return None

    def _paint_help(
        self,
        c,
        img,
        rect: tuple[int, int, int, int],
        ctx: "FlintContext",
    ) -> None:
        from pixie.tokens import TEXT_INVERSE, CYAN_500, TEXT_MUTED
        x0, y0, x1, y1 = rect
        cx = (x0 + x1) // 2
        cy = (y0 + y1) // 2
        font = _default_font(9)

        up_name = self._tool_name(ctx, self._shortcut_up)
        down_name = self._tool_name(ctx, self._shortcut_down)
        left_name = self._tool_name(ctx, self._shortcut_left)
        right_name = self._tool_name(ctx, self._shortcut_right)

        def _label(text: str, x: int, y: int, anchor: str = "mm") -> None:
            c.text((x, y), text, fill=TEXT_INVERSE, font=font, anchor=anchor)

        _label(f"▲ {up_name}", cx, cy - 20)
        _label(f"▼ {down_name}", cx, cy + 20)
        _label(f"◄ {left_name}", cx - 52, cy)
        _label(f"{right_name} ►", cx + 52, cy)

        c.rectangle([cx - 16, cy - 8, cx + 16, cy + 8], fill=CYAN_500)
        c.text((cx, cy), "OK", fill=(0, 0, 0), font=font, anchor="mm")

        c.text((cx, y1 - 2), "[BACK] Close", fill=TEXT_MUTED, font=font, anchor="mb")

    def render(self, draw: ScaledDraw, img, theme: Theme | None = None) -> None:
        t = theme or Theme()
        canvas = Canvas(painter=lambda c, i, rect: self._paint(c, i, rect, t))
        canvas.render(draw, img, (0, 0, img.width, img.height))

    def _paint(self, c, img, rect, t: Theme) -> None:
        from flint import notifications
        x0, y0, w, h = rect

        c.rectangle([x0, y0, x0 + w, y0 + h], fill=t.bg)

        # Status bar
        font_xs = _default_font(t.font_size_xs)
        bar_h = HEADER_H
        c.rectangle([x0, y0, x0 + w, y0 + bar_h], fill=t.status_bg)
        now = time.localtime()
        date_str = time.strftime("%a, %d %b", now)
        c.text((x0 + 4, y0 + 3), "flint", fill=t.accent, font=font_xs)
        c.text((x0 + w // 2, y0 + 3), date_str, fill=t.muted, font=font_xs, anchor="mt")

        body_top = y0 + bar_h + 2

        # Clock
        font_clock = _default_font(36)
        time_str = time.strftime("%H:%M", now)
        clock_y = body_top + 6
        c.text((x0 + w // 2, clock_y), time_str, fill=t.accent, font=font_clock, anchor="mt")

        # Mascot + speech bubble
        mascot_y = clock_y + 44
        mascot_x = x0 + w // 4 - 24

        if not self._mascot_loaded:
            self._mascot = load_mascot()
            self._mascot_loaded = True

        if self._mascot is not None:
            img.paste(self._mascot, (mascot_x, mascot_y), self._mascot)

        msg = notifications.latest() or self._fallback_msg
        if len(msg) > 28:
            msg = msg[:27] + "…"

        bx0 = mascot_x + 54
        by0 = mascot_y + 4
        bx1 = x0 + w - 8
        by1 = mascot_y + 28
        c.rectangle([bx0, by0, bx1, by1], fill=t.status_bg, outline=t.accent, width=1)
        # Tail: two lines forming a small arrow pointing left
        c.line([(bx0, by0 + 6), (bx0 - 6, by0 + 9)], fill=t.accent, width=1)
        c.line([(bx0 - 6, by0 + 9), (bx0, by0 + 12)], fill=t.accent, width=1)
        c.text((bx0 + 6, by0 + 5), msg, fill=t.fg, font=font_xs)

        # D-pad shortcut labels
        dpad_cx = x0 + w // 2
        dpad_cy = mascot_y + 52

        def _label(txt: str, lx: int, ly: int, anchor: str = "mm") -> None:
            c.text((lx, ly), txt, fill=t.muted, font=font_xs, anchor=anchor)

        _label(f"▲ {self._shortcut_up.replace('_', ' ').title()}", dpad_cx, dpad_cy - 14)
        _label(f"▼ {self._shortcut_down.replace('_', ' ').title()}", dpad_cx, dpad_cy + 14)
        _label(f"◄ {self._shortcut_left.replace('_', ' ').title()}", dpad_cx - 60, dpad_cy)
        _label(f"{self._shortcut_right.replace('_', ' ').title()} ►", dpad_cx + 60, dpad_cy)

        # Help panel overlay
        if self._help_panel and self._help_panel.active:
            self._help_panel.render(c, img, t)

        # Key hints
        render_key_hints(c, img, hints=[("OK", "Menu"), ("TAB", "Help")], text_color=t.muted)
