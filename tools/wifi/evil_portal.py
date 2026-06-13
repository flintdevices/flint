"""
Evil Portal — rogue AP with captive portal for credential capture.

Flow: hostapd (AP) → dnsmasq (DHCP + wildcard DNS) → iptables (redirect port 80)
      → embedded Python HTTP server → credentials saved to loot/.

All subprocess calls use argv[] — no shell=True, no string interpolation.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from PIL import Image

from flint.core.dependency import Dependency
from flint.core.nav_mixin import NavigationMixin
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.ui.screens.param_screen import ParamScreen, ParamDef
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.display.theme import (
    ERROR,
    SUCCESS,
    WARNING,
    STONE_400,
)
from flint.ui.theme import Theme
from flint.wifi.evil_portal_runtime import EVIL_PORTAL_RUNTIME

_ASSETS_DIR = Path(__file__).parent / "assets"


def _load_templates() -> dict[str, str]:
    return {
        p.stem: p.read_text(encoding="utf-8")
        for p in sorted(_ASSETS_DIR.glob("*.html"))
    }


_TEMPLATES: dict[str, str] = _load_templates()
_TEMPLATE_KEYS = list(_TEMPLATES.keys())

_HEADER_H = 18
_ROW_H = 14


@flint_tool
class EvilPortalTool(NavigationMixin):
    id = "evil_portal"
    name = "Evil Portal"
    category = "WiFi"
    icon = chr(0xF1EB)  # fa-wifi
    dependencies = [
        Dependency(name="hostapd", required=True),
        Dependency(name="dnsmasq", required=True),
    ]

    def __init__(self) -> None:
        self._param_screen: ParamScreen | None = None
        self._screen_idx = 0
        self._creds_scroll = 0

    # ------------------------------------------------------------------
    # Tool contract
    # ------------------------------------------------------------------

    def init(self, ctx: Any) -> None:
        EVIL_PORTAL_RUNTIME.bind_status_icons(ctx.status_icons)
        self._screen_idx = 0
        self._creds_scroll = 0

        if EVIL_PORTAL_RUNTIME.running:
            self._nav_init("STATUS")
        else:
            self._nav_init("CONFIG")
            ifaces = ctx.hal.sys_net_interfaces() or ["wlan0"]
            default_iface = ifaces[0]
            self._param_screen = ParamScreen(
                title="Evil Portal",
                params=[
                    ParamDef(key="ssid", label="SSID", type="string", default="Free Wifi"),
                    ParamDef(key="template", label="Template", type="enum",
                             default=_TEMPLATE_KEYS[0], choices=_TEMPLATE_KEYS),
                    ParamDef(key="iface", label="Iface", type="iface",
                             default=default_iface, choices=ifaces),
                    ParamDef(key="allow_internet", label="Internet", type="bool",
                             default=False),
                ],
            )

    def deinit(self, ctx: Any) -> None:
        pass

    def render(self, draw: ScaledDraw, img: Image.Image, theme=None) -> None:
        _t = theme or Theme()
        draw.rectangle([0, 0, img.width, img.height], fill=_t.bg)
        if self.current_view == "CONFIG":
            self._render_config(draw, img, _t)
        else:
            self._render_status(draw, img, _t)

    def on_key(self, ctx: Any, key: str) -> str | None:
        if self.current_view == "CONFIG":
            return self._on_key_config(ctx, key)
        else:
            return self._on_key_status(ctx, key)

    # ------------------------------------------------------------------
    # CONFIG screen key handling
    # ------------------------------------------------------------------

    def _on_key_config(self, ctx: Any, key: str) -> str | None:
        if self._param_screen is None:
            return None
        result = self._param_screen.on_key(key)
        if result == "RUN":
            if EVIL_PORTAL_RUNTIME.running:
                return None
            v = self._param_screen.values
            template_key = str(v["template"])
            template_html = _TEMPLATES.get(template_key, list(_TEMPLATES.values())[0])
            EVIL_PORTAL_RUNTIME.start(
                ssid=str(v["ssid"]),
                iface=str(v["iface"]),
                template_key=template_key,
                template_html=template_html,
                allow_internet=bool(v["allow_internet"]),
                ctx=ctx,
            )
            self._screen_idx = 0
            self._nav_push("STATUS")
        elif result == "BACK" or key == "BACK":
            return self._nav_pop()
        return None

    # ------------------------------------------------------------------
    # STATUS screen key handling
    # ------------------------------------------------------------------

    def _on_key_status(self, ctx: Any, key: str) -> str | None:
        if key == "RIGHT":
            self._screen_idx = (self._screen_idx + 1) % 2
        elif key == "LEFT":
            self._screen_idx = (self._screen_idx - 1) % 2
        elif key == "OK":
            EVIL_PORTAL_RUNTIME.stop(ctx)
            return self._nav_pop()
        elif key == "BACK":
            return self._nav_pop()
        elif key == "DOWN" and self._screen_idx == 1:
            with EVIL_PORTAL_RUNTIME._lock:
                creds = list(EVIL_PORTAL_RUNTIME._credentials)
            total_rows = sum(len(e["fields"]) for e in creds)
            self._creds_scroll = min(self._creds_scroll + 1, max(0, total_rows - 1))
        elif key == "UP" and self._screen_idx == 1:
            self._creds_scroll = max(self._creds_scroll - 1, 0)
        return None

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------

    def _render_header(self, draw: ScaledDraw, img: Image.Image, title: str, _t: Theme) -> None:
        font = _default_font(_t.font_size_xs)
        draw.rectangle([0, 0, img.width, _HEADER_H], fill=_t.status_bg)
        draw.text((4, 3), title, fill=_t.accent, font=font)

    def _render_config(self, draw: ScaledDraw, img: Image.Image, _t: Theme) -> None:
        font_sm = _default_font(_t.font_size_xs)
        self._render_header(draw, img, "EVIL PORTAL", _t)

        if self._param_screen is not None:
            self._param_screen.render(draw, img, _t)

        error = EVIL_PORTAL_RUNTIME.error
        if error:
            ey = img.height - HINT_H - 14
            draw.rectangle([0, ey, img.width, img.height - HINT_H], fill=_t.status_bg)
            draw.text((4, ey + 1), error[:44], fill=ERROR, font=font_sm)
            render_key_hints(draw, img, [("OK", "Retry"), ("BACK", "Exit")], text_color=_t.muted)

    def _render_status(self, draw: ScaledDraw, img: Image.Image, _t: Theme) -> None:
        if self._screen_idx == 0:
            self._render_status_main(draw, img, _t)
        else:
            self._render_creds_table(draw, img, _t)

    def _render_status_main(self, draw: ScaledDraw, img: Image.Image, _t: Theme) -> None:
        font_sm = _default_font(_t.font_size_xs)
        self._render_header(draw, img, "EVIL PORTAL ●○", _t)

        y = _HEADER_H + 6
        running = EVIL_PORTAL_RUNTIME.running
        error = EVIL_PORTAL_RUNTIME.error
        ssid = EVIL_PORTAL_RUNTIME.ssid
        template = EVIL_PORTAL_RUNTIME.template
        credentials = EVIL_PORTAL_RUNTIME.credentials

        status_color = SUCCESS if running else _t.muted
        status_text = "RUNNING" if running else "STOPPED"
        draw.text((4, y), f"Status: {status_text}", fill=status_color, font=font_sm)
        y += 14

        if error:
            for chunk in [error[i:i+44] for i in range(0, min(len(error), 88), 44)]:
                draw.text((4, y), chunk, fill=ERROR, font=font_sm)
                y += 13

        draw.text((4, y), f"SSID:     {ssid}", fill=_t.fg, font=font_sm)
        y += 14
        draw.text((4, y), f"Template: {template}", fill=_t.fg, font=font_sm)
        y += 14

        cred_count = len(credentials)
        last = credentials[-1] if credentials else None

        cred_color = WARNING if cred_count else _t.muted
        draw.text((4, y), f"Creds: {cred_count}", fill=cred_color, font=font_sm)
        y += 14

        if last:
            y += 2
            draw.rectangle([2, y - 1, img.width - 2, y + 26], fill=_t.muted)
            draw.text((4, y), f"IP: {last['ip']}", fill=_t.fg, font=font_sm)
            y += 13
            first_field = next(iter(last["fields"].items()), ("?", "?"))
            truncated = str(first_field[1])[:28]
            draw.text((4, y), f"{first_field[0]}: {truncated}", fill=WARNING, font=font_sm)

        action = "Stop" if running else "Back"
        render_key_hints(draw, img, [("◄ ►", "Screens"), ("OK", action), ("BACK", "Exit")],
                         text_color=_t.muted)

    def _render_creds_table(self, draw: ScaledDraw, img: Image.Image, _t: Theme) -> None:
        font_sm = _default_font(_t.font_size_xs)
        self._render_header(draw, img, "EVIL PORTAL ○●", _t)

        content_y = _HEADER_H
        content_h = img.height - _HEADER_H - HINT_H

        draw.rectangle([0, content_y, img.width, content_y + _ROW_H], fill=_t.status_bg)
        draw.text((4, content_y + 2), "IP", fill=_t.muted, font=font_sm)
        draw.text((84, content_y + 2), "FIELD", fill=_t.muted, font=font_sm)
        draw.text((164, content_y + 2), "VALUE", fill=_t.muted, font=font_sm)
        content_y += _ROW_H

        creds = EVIL_PORTAL_RUNTIME.credentials

        rows: list[tuple[str, str, str]] = []
        for entry in creds:
            ip = entry["ip"]
            for k, v in entry["fields"].items():
                rows.append((ip, k[:10], str(v)[:18]))

        visible_h = content_h - _ROW_H
        max_rows = max(1, visible_h // _ROW_H)
        visible = rows[self._creds_scroll: self._creds_scroll + max_rows]

        from flint.display.theme import BG_ELEVATED, BG_SECONDARY
        for i, (ip, field, val) in enumerate(visible):
            ry = content_y + i * _ROW_H
            bg = BG_ELEVATED if i % 2 == 0 else BG_SECONDARY
            draw.rectangle([0, ry, img.width - 3, ry + _ROW_H - 1], fill=bg)
            draw.text((4, ry + 2), ip, fill=_t.fg, font=font_sm)
            draw.text((84, ry + 2), field, fill=_t.fg, font=font_sm)
            draw.text((164, ry + 2), val, fill=WARNING, font=font_sm)

        if len(rows) > max_rows and max_rows > 0:
            bar_h = max(4, content_h * max_rows // len(rows))
            bar_y = (
                _HEADER_H + _ROW_H
                + (content_h - _ROW_H - bar_h) * self._creds_scroll
                // max(1, len(rows) - max_rows)
            )
            draw.rectangle([img.width - 2, bar_y, img.width - 1, bar_y + bar_h], fill=STONE_400)

        if not rows:
            draw.text((4, content_y + 6), "No credentials captured yet.", fill=_t.muted, font=font_sm)

        render_key_hints(draw, img, [("◄ ►", "Screens"), ("▲▼", "Scroll")], text_color=_t.muted)
