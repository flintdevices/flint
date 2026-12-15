from __future__ import annotations

import random
import time
from typing import TYPE_CHECKING

from flint.core.i18n import N_, tr
from flint.core.prefs import PrefsStore
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.ui.key_hints import HINT_H, render_key_hints
from flint.ui.mascot import load_mascot
from flint.display.theme import EINK_INK, EINK_PAPER
from flint.ui.primitives import HEADER_H
from flint.ui.theme import Theme
from pixie.widgets.canvas import Canvas

if TYPE_CHECKING:
    from flint.core.context import FlintContext
    from pixie.screen import Screen

_FALLBACK_MESSAGES = [
    N_("Ready to hack!"),
    N_("Stay stealthy."),
    N_("All systems go."),
    N_("What will you break today?"),
    N_("Keep it legal."),
]



@flint_tool
class HomeTool:
    id = "home"
    name = N_("Home")
    category = N_("System")
    icon = None
    help_text = N_("""\
The flint home screen with D-pad shortcuts.

# Controls
OK      Open menu
▲▼◄►    Launch shortcut tool
ESC     Exit
""")
    hidden = True

    @property
    def help_painter(self):
        return lambda draw, img, rect: self._paint_help(draw, img, rect, self._ctx, self._theme_cache)

    def __init__(self, menu_screen: "Screen | None" = None) -> None:
        self._menu_screen = menu_screen
        self._mascot = None
        self._mascot_loaded = False
        self._shortcut_up: str = "settings"
        self._shortcut_down: str = "file_manager"
        self._shortcut_left: str = "codegotchi"
        self._shortcut_right: str = "sysmon"
        self._fallback_msg: str = random.choice(_FALLBACK_MESSAGES)
        self._ctx: "FlintContext | None" = None
        self._theme_cache: "Theme | None" = None

    def init(self, ctx: "FlintContext") -> None:
        prefs = PrefsStore.load()
        self._shortcut_up = prefs.shortcut_up
        self._shortcut_down = prefs.shortcut_down
        self._shortcut_left = prefs.shortcut_left
        self._shortcut_right = prefs.shortcut_right
        self._mascot = None  # loaded lazily on first render
        self._mascot_loaded = False
        self._ctx = ctx

    def deinit(self, ctx: "FlintContext") -> None:
        self._mascot = None
        self._mascot_loaded = False

    def _tool_name(self, ctx: "FlintContext", tool_id: str) -> str:
        try:
            tool = ctx.registry.get(tool_id)  # type: ignore[union-attr]
            if tool:
                return tr(tool.name)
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
        if key == "OK":
            if self._menu_screen is not None:
                ctx.nav.push(self._menu_screen)  # type: ignore[union-attr]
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
        theme: "Theme | None" = None,
    ) -> None:
        t = theme or Theme()
        x0, y0, x1, y1 = rect
        cx = (x0 + x1) // 2
        cy = (y0 + y1) // 2
        font = _default_font(9)

        up_name = self._tool_name(ctx, self._shortcut_up)
        down_name = self._tool_name(ctx, self._shortcut_down)
        left_name = self._tool_name(ctx, self._shortcut_left)
        right_name = self._tool_name(ctx, self._shortcut_right)

        def _dir(arrow: str, name: str, x: int, y: int, anchor: str = "mm") -> None:
            c.text((x, y), f"{arrow} {name}", fill=t.accent, font=font, anchor=anchor)

        _dir("▲", up_name, cx, cy - 22)
        _dir("▼", down_name, cx, cy + 22)
        _dir("◄", left_name, x0 + 4, cy, anchor="lm")
        _dir("►", right_name, x1 - 4, cy, anchor="rm")

        c.rectangle([cx - 18, cy - 9, cx + 18, cy + 9], fill=t.accent)
        c.text((cx, cy), tr("Menu"), fill=t.bg, font=font, anchor="mm")

        c.text((cx, y1 - 2), tr("[BACK] Close"), fill=t.muted, font=font, anchor="mb")

    def render(self, draw: ScaledDraw, img, theme: Theme | None = None) -> None:
        t = theme or Theme()
        self._theme_cache = t
        canvas = Canvas(painter=lambda c, i, rect: self._paint(c, i, rect, t))
        canvas.render(draw, img, (0, 0, img.width, img.height))

    def _paint(self, c, img, rect, t: Theme) -> None:
        from flint import notifications
        x0, y0, w, h = rect

        _eink = getattr(t, "eink", False)
        c.rectangle([x0, y0, x0 + w, y0 + h], fill=t.bg)

        # Status bar — just the "flint" label
        font_xs = _default_font(t.font_size_xs)
        bar_h = HEADER_H
        c.rectangle([x0, y0, x0 + w, y0 + bar_h], fill=EINK_INK if _eink else t.status_bg)
        c.text((x0 + 4, y0 + 3), "flint", fill=EINK_PAPER if _eink else t.accent, font=font_xs)

        body_top = y0 + bar_h + 2

        # Clock
        now = time.localtime()
        font_clock = _default_font(36)
        time_str = time.strftime("%H:%M", now)
        clock_y = body_top + 4
        c.text((x0 + w // 2, clock_y), time_str, fill=t.accent, font=font_clock, anchor="mt")

        # Date below clock
        date_str = time.strftime("%a, %d %b", now)
        c.text((x0 + w // 2, clock_y + 42), date_str, fill=t.muted, font=font_xs, anchor="mt")

        # Mascot + speech bubble
        mascot_y = clock_y + 56
        mascot_x = x0 + w // 4 - 24

        if not self._mascot_loaded:
            self._mascot = load_mascot()
            self._mascot_loaded = True

        if self._mascot is not None:
            img.paste(self._mascot, (mascot_x, mascot_y), self._mascot)

        msg = notifications.latest() or tr(self._fallback_msg)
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

        # Version: small, muted, bottom-right just above the footer. The top-left of
        # the screen belongs to the shell's status bar (it overdraws this screen's own).
        from flint.config import VERSION
        c.text(
            (x0 + w - 4, y0 + h - HINT_H - 2),
            f"v{VERSION}",
            fill=t.muted,
            font=font_xs,
            anchor="rb",
        )

        # Key hints
        render_key_hints(c, img, hints=[("OK", tr("Menu")), ("ESC 1s", tr("Exit"))], text_color=t.muted, eink=_eink)
