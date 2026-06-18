from __future__ import annotations

import time
from typing import TYPE_CHECKING

from PIL import Image

from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import BG_ELEVATED, ERROR, STONE_700, WARNING, load_icon_font
from flint.gotchi.pet import render_pet
from flint.gotchi.runtime import CLAUDEGOTCHI_RUNTIME
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.primitives import draw_tool_header, HEADER_H
from flint.web import claudegotchi as _claudegotchi
from flint.web.runtime import RUNTIME as WEB_RUNTIME

if TYPE_CHECKING:
    from flint.core.context import FlintContext
    from flint.ui.theme import Theme

_TIER_NAMES = ["Egg", "Chick", "Claude", "Legend"]
_TIER_XP_MAX = [100, 500, 2000, 9999]

_SCREENS = 3
_SCREEN_LABELS = ["Status", "Stats", "Install"]

_PET_X = 56
_PAD_X = 12
_INFO_X = 120


@flint_tool
class ClaudegotchiTool:
    id = "claudegotchi"
    name = "Claudegotchi"
    category = "Tools"
    icon = chr(0xF1AE)

    def __init__(self) -> None:
        self._screen: int = 0
        self._frame: int = 0
        self._install_url: str = ""
        self._qr_img = None  # PIL Image | None, cached after first render of screen 2
        self._prev_tier: int = 0
        self._happy_until: float = 0.0
        self._last_tool_seen: str = ""
        self._last_tool_time: float = 0.0

    def init(self, ctx: "FlintContext") -> None:
        CLAUDEGOTCHI_RUNTIME.start(ctx)
        self._prev_tier = CLAUDEGOTCHI_RUNTIME.tier

    def deinit(self, ctx: "FlintContext") -> None:
        self._install_url = ""
        self._qr_img = None
        self._prev_tier = 0
        self._happy_until = 0.0
        self._last_tool_seen = ""
        self._last_tool_time = 0.0

    def _resolve_state(self, rt) -> str:
        now = time.monotonic()
        current_tool = rt.last_tool or ""
        current_tier = rt.tier

        if rt.approval_pending:
            return "approval"

        if current_tool != self._last_tool_seen:
            self._last_tool_seen = current_tool
            if current_tool:
                self._last_tool_time = now

        if current_tier > self._prev_tier:
            self._prev_tier = current_tier
            self._happy_until = now + 2.0

        if now < self._happy_until:
            return "happy"

        if rt.connected and current_tool and rt.status == "thinking":
            return "thinking"

        recently_active = current_tool and (now - self._last_tool_time) < 3.0

        if rt.connected and recently_active:
            return "working"

        return "idle"

    def render(self, draw: ScaledDraw, img: Image.Image, theme: "Theme | None" = None) -> None:
        from flint.ui.theme import Theme
        _t = theme or Theme()
        w, h = img.size
        font_sm = _default_font(_t.font_size_sm)
        font_base = _default_font(_t.font_size_md)

        draw.rectangle([0, 0, w, h], fill=_t.bg)
        draw_tool_header(draw, img, self.name, title_color=_t.fg, bg_color=_t.status_bg)
        draw.text((w - 4, 3), _SCREEN_LABELS[self._screen], font=font_sm, fill=_t.muted, anchor="rt")

        rt = CLAUDEGOTCHI_RUNTIME
        rt.tick_approval_timeout()
        stats = rt.stats
        tier = rt.tier
        body_y = HEADER_H + (h - HEADER_H - HINT_H) // 2

        render_draw = draw._draw if hasattr(draw, "_draw") else draw
        _state = self._resolve_state(rt)
        render_pet(render_draw, _PET_X, body_y, tier, self._frame, _state)  # type: ignore[arg-type]
        self._frame = (self._frame + 1) % 64

        if rt.approval_pending:
            self._render_approval(draw, img, rt, font_sm, font_base, _t)
            return

        if self._screen == 0:
            self._render_status(draw, stats, rt, body_y, font_sm, font_base, _t)
        elif self._screen == 1:
            self._render_stats(draw, stats, tier, w, body_y, font_sm, font_base, _t)
        else:
            self._render_install(draw, img, font_sm, font_base, _t)

        hints = [("◄ ►", "Screen"), ("BACK", "Exit")]
        if rt.connected:
            hints.insert(0, ("F1", "Stop"))
        else:
            hints.insert(0, ("F1", "Start"))
        if self._screen == 0 and rt.error:
            hints.insert(0, ("OK", "Clear"))
        render_key_hints(draw, img, hints, text_color=_t.muted)

    def _render_status(self, draw, stats, rt, cy, font_sm, font_base, _t) -> None:
        err = rt.error
        if err:
            draw.text((_INFO_X, cy - 28), "TCP ERROR:", font=font_sm, fill=ERROR)
            draw.text((_INFO_X, cy - 16), err[:32], font=font_sm, fill=ERROR)
        rows = [
            ("STATUS", rt.status),
            ("TOOL", rt.last_tool or "—"),
            ("SESSION", f"{rt.session_tool_calls} calls"),
            ("STREAK", f"{stats.streak} day{'s' if stats.streak != 1 else ''}"),
            ("CLIENT", "CC + OC" if rt.connected else "—"),
        ]
        for i, (label, value) in enumerate(rows):
            y = cy - 24 + i * 14 + (16 if err else 0)
            draw.text((_INFO_X, y), label, font=font_sm, fill=_t.muted)
            draw.text((_INFO_X + 56, y), value, font=font_sm, fill=_t.fg)

    def _render_stats(self, draw, stats, tier, w, cy, font_sm, font_base, _t) -> None:
        xp = stats.lifetime_tool_calls
        xp_max = _TIER_XP_MAX[min(tier, 3)]
        rows = [
            ("TIER", _TIER_NAMES[tier]),
            ("XP", f"{xp} / {xp_max}"),
            ("SESSIONS", str(stats.lifetime_sessions)),
            ("STREAK", f"{stats.streak} day{'s' if stats.streak != 1 else ''}"),
        ]
        for i, (label, value) in enumerate(rows):
            y = cy - 24 + i * 14
            draw.text((_INFO_X, y), label, font=font_sm, fill=_t.muted)
            draw.text((_INFO_X + 56, y), value, font=font_sm, fill=_t.fg)

        bar_y = cy + 28
        bar_w = w - _INFO_X - _PAD_X
        draw.rectangle([_INFO_X, bar_y, _INFO_X + bar_w, bar_y + 6], fill=BG_ELEVATED)
        xp_prev = [0, 100, 500, 2000][min(tier, 3)]
        if xp_max > xp_prev:
            fill_w = int(bar_w * min(xp - xp_prev, xp_max - xp_prev) / (xp_max - xp_prev))
            if fill_w > 0:
                draw.rectangle([_INFO_X, bar_y, _INFO_X + fill_w, bar_y + 6], fill=_t.accent)

    def _render_approval(self, draw, img, rt, font_sm, font_base, _t) -> None:
        w, h = img.size
        ctx_text = rt.approval_context
        if len(ctx_text) > 28:
            ctx_text = ctx_text[:25] + "..."

        # Right-side panel — pet remains at its normal position on the left
        panel_x = _INFO_X - _PAD_X
        panel_y = HEADER_H + 2
        panel_b = h - HINT_H - 2
        draw.rectangle([panel_x, panel_y, w - 2, panel_b], fill=STONE_700)

        cx = panel_x + (w - panel_x) // 2

        font_icon = load_icon_font(_t.font_size_sm)
        draw.text((cx, panel_y + 8), chr(0xF071), font=font_icon, fill=WARNING, anchor="mt")

        draw.text((cx, panel_y + 24), "PERMISSION", font=font_sm, fill=WARNING, anchor="mm")
        draw.text((cx, panel_y + 36), "REQUEST", font=font_sm, fill=WARNING, anchor="mm")

        draw.line([panel_x + 4, panel_y + 42, w - 6, panel_y + 42], fill=_t.muted)

        draw.text((cx, panel_y + 54), ctx_text, font=font_sm, fill=_t.fg, anchor="mm")

        render_key_hints(draw, img, [("OK", "Allow"), ("F2", "Deny")], text_color=_t.muted)

    def _render_install(self, draw, img, font_sm, font_base, _t) -> None:
        draw.text((_INFO_X, HEADER_H + 8), "Install hooks on PC:", font=font_sm, fill=_t.muted)
        if not self._install_url:
            hostname = _claudegotchi.device_hostname()
            port = WEB_RUNTIME.port or 8080
            url = f"http://{hostname}.local:{port}/claudegotchi/install.sh"
            self._install_url = url
            self._qr_img = self._make_qr(url)
        w = img.size[0]
        full_cmd = "curl " + self._install_url + " | bash"
        available_w = w - _INFO_X - _PAD_X
        y = HEADER_H + 24
        if draw.textlength(full_cmd, font=font_sm) > available_w:
            remaining = full_cmd
            while remaining:
                for i in range(len(remaining), 0, -1):
                    if draw.textlength(remaining[:i], font=font_sm) <= available_w:
                        draw.text((_INFO_X, y), remaining[:i], font=font_sm, fill=_t.accent)
                        remaining = remaining[i:]
                        y += 12
                        break
                else:
                    draw.text((_INFO_X, y), remaining, font=font_sm, fill=_t.accent)
                    break
        else:
            draw.text((_INFO_X, y), full_cmd, font=font_sm, fill=_t.accent)
        qr_y = y + 14
        if self._qr_img is not None:
            img.paste(self._qr_img, (_INFO_X, qr_y))
        else:
            draw.text((_INFO_X, qr_y), "(qrcode unavailable)", font=font_sm, fill=_t.muted)

    def _make_qr(self, url: str):
        try:
            import qrcode
            from PIL import Image as PILImage
            qr = qrcode.QRCode(box_size=2, border=1)
            qr.add_data(url)
            qr.make(fit=True)
            qr_img = qr.make_image(fill_color="white", back_color="black").convert("RGB")
            return qr_img.resize((60, 60), PILImage.Resampling.NEAREST)
        except Exception:
            return None

    def on_key(self, ctx: "FlintContext", key: str) -> str | None:
        rt = CLAUDEGOTCHI_RUNTIME
        if rt.approval_pending:
            if key in ("OK", "LONG_OK"):
                rt.respond_approval(True)
            elif key == "KEY2":
                rt.respond_approval(False)
            return None
        if key == "KEY1":
            if rt.connected:
                rt.stop()
            else:
                rt.start(ctx)
            return None
        if self._screen == 0 and key in ("OK", "LONG_OK"):
            with rt._lock:
                rt._error = None
            return None
        if key in ("BACK", "LONG_BACK"):
            return "BACK"
        if key in ("RIGHT", "DOWN"):
            self._screen = (self._screen + 1) % _SCREENS
        elif key in ("LEFT", "UP"):
            self._screen = (self._screen - 1) % _SCREENS
        return None
