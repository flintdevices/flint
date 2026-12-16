"""
Evil Portal — rogue AP with captive portal for credential capture.

Flow: hostapd (AP) → dnsmasq (DHCP + wildcard DNS) → iptables (redirect port 80)
      → embedded Python HTTP server → credentials saved to loot/.

All subprocess calls use argv[] — no shell=True, no string interpolation.
"""
from __future__ import annotations
from flint.core.i18n import N_, tr

import time
from pathlib import Path
from typing import Any, Callable


from flint.core.dependency import Dependency
from flint.core.nav_mixin import NavigationMixin
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from pixie.screens.param_screen import ParamScreen, ParamDef
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.display.theme import BG_ELEVATED, ERROR, SUCCESS, WARNING
from flint.ui.theme import Theme
from flint.wifi.evil_portal_runtime import EVIL_PORTAL_RUNTIME
from pixie.layout import text_row_height
from pixie.widgets import ROW_H

_ASSETS_DIR = Path(__file__).parent / "assets"


def _load_templates() -> dict[str, str]:
    return {
        p.stem: p.read_text(encoding="utf-8")
        for p in sorted(_ASSETS_DIR.glob("*.html"))
    }


_TEMPLATES: dict[str, str] = _load_templates()
_TEMPLATE_KEYS = list(_TEMPLATES.keys())

# Custom flat header (title text at y=3, no gradient chrome); height derived
# from font metrics instead of a hand-picked literal (ADR-0020). Theme(), not
# pixie.tokens.TEXT_SIZE, is the source here — raw_color_guard bans tools/
# from importing raw tokens directly (Theme.font_size_xs == TEXT_SIZE["xs"]).
_HEADER_H = 3 + text_row_height(Theme().font_size_xs)
_ROW_H = ROW_H  # tracks pixie.widgets.scrollable_table's row height


@flint_tool
class EvilPortalTool(NavigationMixin):
    id = "evil_portal"
    name = N_('Evil Portal')
    category = N_('WiFi')
    icon = chr(0xF1EB)  # fa-wifi
    help_text = N_('Serves a captive portal page to capture credentials.\n\n# Controls\nOK      Start / stop\nESC     Exit\n')
    dependencies = [
        Dependency(name="hostapd", required=True),
        Dependency(name="dnsmasq", required=True),
    ]

    cli_params: list[ParamDef] = [
        ParamDef(key="ssid", label=tr('SSID'), type="string", default="Free Wifi"),
        ParamDef(key="template", label=tr('Template'), type="enum",
                 default=_TEMPLATE_KEYS[0], choices=_TEMPLATE_KEYS),
        ParamDef(key="iface", label=tr('Iface'), type="string", default="wlan0"),
        ParamDef(key="allow_internet", label=tr('Internet'), type="bool", default=False),
    ]

    def cli_run(
        self,
        ctx: Any,
        args: dict,
        emit: Callable[[dict], None],
        should_stop: Callable[[], bool],
    ) -> None:
        if EVIL_PORTAL_RUNTIME.running:
            emit({"type": "line", "text": "evil portal is already running"})
            return

        template_key = str(args.get("template", _TEMPLATE_KEYS[0]))
        template_html = _TEMPLATES.get(template_key, list(_TEMPLATES.values())[0])
        EVIL_PORTAL_RUNTIME.start(
            ssid=str(args.get("ssid", "Free Wifi")),
            iface=str(args.get("iface", "wlan0")),
            template_key=template_key,
            template_html=template_html,
            allow_internet=bool(args.get("allow_internet", False)),
            ctx=ctx,
        )
        emit({"type": "line", "text": f"portal starting: ssid={EVIL_PORTAL_RUNTIME.ssid} "
                                       f"iface={EVIL_PORTAL_RUNTIME.iface}"})

        reported = 0
        while EVIL_PORTAL_RUNTIME.running and not should_stop():
            creds = EVIL_PORTAL_RUNTIME.credentials
            for entry in creds[reported:]:
                emit({"type": "line",
                      "text": f"credential captured from {entry['ip']}: {entry['fields']}"})
            reported = len(creds)
            time.sleep(0.5)

        EVIL_PORTAL_RUNTIME.stop(ctx)
        error = EVIL_PORTAL_RUNTIME.error
        if error:
            emit({"type": "line", "text": f"error: {error}"})
        emit({"type": "result", "data": {"credentials": EVIL_PORTAL_RUNTIME.credentials}})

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
                title=tr('Evil Portal'),
                params=[
                    ParamDef(key="ssid", label=tr('SSID'), type="string", default="Free Wifi"),
                    ParamDef(key="template", label=tr('Template'), type="enum",
                             default=_TEMPLATE_KEYS[0], choices=_TEMPLATE_KEYS),
                    ParamDef(key="iface", label=tr('Iface'), type="iface",
                             default=default_iface, choices=ifaces),
                    ParamDef(key="allow_internet", label=tr('Internet'), type="bool",
                             default=False),
                ],
            )

    def deinit(self, ctx: Any) -> None:
        pass

    def render(self, c: ScaledDraw, img, theme=None) -> None:
        _t = theme or Theme()
        c.rectangle([0, 0, img.width, img.height], fill=_t.bg)
        if self.current_view == "CONFIG":
            self._render_config(c, img, _t)
        else:
            self._render_status(c, img, _t)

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

    def _render_header(self, c: ScaledDraw, img, title: str, _t: Theme) -> None:
        font = _default_font(_t.font_size_xs)
        c.rectangle([0, 0, img.width, _HEADER_H], fill=_t.status_bg)
        c.text((4, 3), title, fill=_t.accent, font=font)

    def _render_config(self, c: ScaledDraw, img, _t: Theme) -> None:
        font_sm = _default_font(_t.font_size_xs)
        self._render_header(c, img, tr('EVIL PORTAL'), _t)

        if self._param_screen is not None:
            self._param_screen.render(c, img, _t)

        error = EVIL_PORTAL_RUNTIME.error
        if error:
            ey = img.height - HINT_H - 14
            c.rectangle([0, ey, img.width, img.height - HINT_H], fill=_t.status_bg)
            c.text((4, ey + 1), error[:44], fill=ERROR, font=font_sm)
            render_key_hints(c, img, [("OK", tr('Retry')), ("ESC", tr('Exit'))], text_color=_t.muted)

    def _render_status(self, c: ScaledDraw, img, _t: Theme) -> None:
        if self._screen_idx == 0:
            self._render_status_main(c, img, _t)
        else:
            self._render_creds_table(c, img, _t)

    def _render_status_main(self, c: ScaledDraw, img, _t: Theme) -> None:
        font_sm = _default_font(_t.font_size_xs)
        self._render_header(c, img, tr('EVIL PORTAL ●○'), _t)

        y = _HEADER_H + 6
        running = EVIL_PORTAL_RUNTIME.running
        error = EVIL_PORTAL_RUNTIME.error
        ssid = EVIL_PORTAL_RUNTIME.ssid
        template = EVIL_PORTAL_RUNTIME.template
        credentials = EVIL_PORTAL_RUNTIME.credentials

        status_color = SUCCESS if running else _t.muted
        status_text = tr('RUNNING') if running else tr('STOPPED')
        c.text((4, y), tr('Status: {status_text}').format(status_text=status_text), fill=status_color, font=font_sm)
        y += 14

        if error:
            for chunk in [error[i:i+44] for i in range(0, min(len(error), 88), 44)]:
                c.text((4, y), chunk, fill=ERROR, font=font_sm)
                y += 13

        c.text((4, y), tr('SSID:     {ssid}').format(ssid=ssid), fill=_t.fg, font=font_sm)
        y += 14
        c.text((4, y), tr('Template: {template}').format(template=template), fill=_t.fg, font=font_sm)
        y += 14

        cred_count = len(credentials)
        last = credentials[-1] if credentials else None

        cred_color = WARNING if cred_count else _t.muted
        c.text((4, y), tr('Creds: {cred_count}').format(cred_count=cred_count), fill=cred_color, font=font_sm)
        y += 14

        if last:
            y += 2
            c.rectangle([2, y - 1, img.width - 2, y + 26], fill=_t.muted)
            c.text((4, y), tr('IP: {value_0}').format(value_0=last['ip']), fill=_t.fg, font=font_sm)
            y += 13
            first_field = next(iter(last["fields"].items()), ("?", "?"))
            truncated = str(first_field[1])[:28]
            c.text((4, y), tr('{value_0}: {truncated}').format(value_0=first_field[0], truncated=truncated), fill=WARNING, font=font_sm)

        action = tr('Stop') if running else tr('Back')
        render_key_hints(c, img, [("◄ ►", tr('Screens')), ("OK", action), ("ESC", tr('Exit'))],
                         text_color=_t.muted)

    def _render_creds_table(self, c: ScaledDraw, img, _t: Theme) -> None:
        font_sm = _default_font(_t.font_size_xs)
        self._render_header(c, img, tr('EVIL PORTAL ○●'), _t)

        content_y = _HEADER_H
        content_h = img.height - _HEADER_H - HINT_H

        c.rectangle([0, content_y, img.width, content_y + _ROW_H], fill=_t.status_bg)
        c.text((4, content_y + 2), tr('IP'), fill=_t.muted, font=font_sm)
        c.text((84, content_y + 2), tr('FIELD'), fill=_t.muted, font=font_sm)
        c.text((164, content_y + 2), tr('VALUE'), fill=_t.muted, font=font_sm)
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

        for i, (ip, field, val) in enumerate(visible):
            ry = content_y + i * _ROW_H
            bg = BG_ELEVATED if i % 2 == 0 else _t.status_bg
            c.rectangle([0, ry, img.width - 3, ry + _ROW_H - 1], fill=bg)
            c.text((4, ry + 2), ip, fill=_t.fg, font=font_sm)
            c.text((84, ry + 2), field, fill=_t.fg, font=font_sm)
            c.text((164, ry + 2), val, fill=WARNING, font=font_sm)

        if len(rows) > max_rows and max_rows > 0:
            bar_h = max(4, content_h * max_rows // len(rows))
            bar_y = (
                _HEADER_H + _ROW_H
                + (content_h - _ROW_H - bar_h) * self._creds_scroll
                // max(1, len(rows) - max_rows)
            )
            c.rectangle([img.width - 2, bar_y, img.width - 1, bar_y + bar_h], fill=_t.muted)

        if not rows:
            c.text((4, content_y + 6), tr('No credentials captured yet.'), fill=_t.muted, font=font_sm)

        render_key_hints(c, img, [("◄ ►", tr('Screens')), ("▲▼", tr('Scroll'))], text_color=_t.muted)
