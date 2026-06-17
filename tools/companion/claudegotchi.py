from __future__ import annotations

from typing import TYPE_CHECKING

from PIL import Image

from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw
from flint.display.theme import (
    BG_PRIMARY,
    BG_ELEVATED,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_ACCENT,
    CYAN_500, ERROR,
    load_font,
)
from flint.gotchi.pet import render_pet
from flint.gotchi.runtime import CLAUDEGOTCHI_RUNTIME
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.primitives import draw_tool_header, HEADER_H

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
        self._install_ip: str = ""
        self._install_url: str = ""
        self._qr_img = None  # PIL Image | None, cached after first render of screen 2

    def init(self, ctx: "FlintContext") -> None:
        CLAUDEGOTCHI_RUNTIME.start(ctx)

    def deinit(self, ctx: "FlintContext") -> None:
        pass

    def render(self, draw: ScaledDraw, img: Image.Image, theme: "Theme | None" = None) -> None:
        w, h = img.size
        font_sm = load_font("sm")
        font_base = load_font("base")

        draw.rectangle([0, 0, w, h], fill=BG_PRIMARY)
        draw_tool_header(draw, img, self.name)
        draw.text((w - 4, 3), _SCREEN_LABELS[self._screen], font=font_sm, fill=TEXT_SECONDARY, anchor="rt")

        rt = CLAUDEGOTCHI_RUNTIME
        stats = rt.stats
        tier = rt.tier
        body_y = HEADER_H + (h - HEADER_H - HINT_H) // 2

        render_draw = draw._draw if hasattr(draw, "_draw") else draw
        render_pet(render_draw, _PET_X, body_y, tier, self._frame)  # type: ignore[arg-type]
        self._frame = (self._frame + 1) % 32

        if rt.approval_pending:
            self._render_approval(draw, img, rt, font_sm, font_base)
            return

        if self._screen == 0:
            self._render_status(draw, stats, rt, body_y, font_sm, font_base)
        elif self._screen == 1:
            self._render_stats(draw, stats, tier, w, body_y, font_sm, font_base)
        else:
            self._render_install(draw, img, font_sm, font_base)

        render_key_hints(draw, img, [("◄►", "screen"), ("BACK", "exit")])

    def _render_status(self, draw, stats, rt, cy, font_sm, font_base) -> None:
        if rt._error:
            err = rt._error[:32]
            draw.text((_INFO_X, cy - 30), "TCP ERROR:", font=font_sm, fill=ERROR)
            draw.text((_INFO_X, cy - 16), err, font=font_sm, fill=ERROR)
        rows = [
            ("STATUS", rt.status),
            ("TOOL", rt.last_tool or "—"),
            ("SESSION", f"{rt.session_tool_calls} calls"),
            ("STREAK", f"{stats.streak} day{'s' if stats.streak != 1 else ''}"),
        ]
        for i, (label, value) in enumerate(rows):
            y = cy - 24 + i * 14 + (16 if rt._error else 0)
            draw.text((_INFO_X, y), label, font=font_sm, fill=TEXT_MUTED)
            draw.text((_INFO_X + 56, y), value, font=font_sm, fill=TEXT_PRIMARY)

    def _render_stats(self, draw, stats, tier, w, cy, font_sm, font_base) -> None:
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
            draw.text((_INFO_X, y), label, font=font_sm, fill=TEXT_MUTED)
            draw.text((_INFO_X + 56, y), value, font=font_sm, fill=TEXT_PRIMARY)

        bar_y = cy + 28
        bar_w = w - _INFO_X - _PAD_X
        draw.rectangle([_INFO_X, bar_y, _INFO_X + bar_w, bar_y + 6], fill=BG_ELEVATED)
        xp_prev = [0, 100, 500, 2000][min(tier, 3)]
        if xp_max > xp_prev:
            fill_w = int(bar_w * min(xp - xp_prev, xp_max - xp_prev) / (xp_max - xp_prev))
            if fill_w > 0:
                draw.rectangle([_INFO_X, bar_y, _INFO_X + fill_w, bar_y + 6], fill=CYAN_500)

    def _render_approval(self, draw, img, rt, font_sm, font_base) -> None:
        w, h = img.size
        ctx_text = rt.approval_context
        if len(ctx_text) > 34:
            ctx_text = ctx_text[:31] + "..."
        draw.text((w // 2, HEADER_H + 16), "PERMISSION REQUEST", font=font_sm, fill=TEXT_ACCENT, anchor="mm")
        draw.line([_INFO_X, HEADER_H + 26, w - _PAD_X, HEADER_H + 26], fill=TEXT_MUTED)
        draw.text((w // 2, HEADER_H + 40), ctx_text, font=font_base, fill=TEXT_PRIMARY, anchor="mm")
        render_key_hints(draw, img, [("OK", "allow"), ("BACK", "deny")])

    def _render_install(self, draw, img, font_sm, font_base) -> None:
        draw.text((_INFO_X, HEADER_H + 8), "Install hooks on PC:", font=font_sm, fill=TEXT_SECONDARY)
        if not self._install_ip:
            from flint.web.claudegotchi import device_ip
            from flint.web.runtime import RUNTIME as WEB_RUNTIME
            self._install_ip = device_ip()
            port = WEB_RUNTIME.port or 8080
            url = f"http://{self._install_ip}:{port}/claudegotchi/install.sh"
            self._install_url = url
            self._qr_img = self._make_qr(url)
        draw.text((_INFO_X, HEADER_H + 22), "curl " + self._install_url + " | bash", font=font_sm, fill=TEXT_ACCENT)
        if self._qr_img is not None:
            img.paste(self._qr_img, (_INFO_X, HEADER_H + 38))
        else:
            draw.text((_INFO_X, HEADER_H + 38), "(qrcode unavailable)", font=load_font("sm"), fill=TEXT_MUTED)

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
            if key == "OK":
                rt.respond_approval(True)
            elif key == "BACK":
                rt.respond_approval(False)
            return None
        if key == "BACK":
            return "BACK"
        if key in ("RIGHT", "DOWN"):
            self._screen = (self._screen + 1) % _SCREENS
        elif key in ("LEFT", "UP"):
            self._screen = (self._screen - 1) % _SCREENS
        return None
