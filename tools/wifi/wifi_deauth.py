import threading
from typing import Any
from PIL import Image

from flint.core.dependency import Dependency
from flint.core.nav_mixin import NavigationMixin
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import ERROR, SUCCESS, WARNING, INFO
from flint.ui.theme import Theme
from flint.ui.screens.param_screen import ParamScreen, ParamDef
from flint.ui.key_hints import render_key_hints

_HEADER_H = 18

_WARN_LINES = [
    "AUTHORIZED USE ONLY",
    "",
    "Use only on networks you own",
    "or have explicit written",
    "permission to test.",
    "Unauthorized use is illegal.",
]


@flint_tool
class WifiDeauth(NavigationMixin):
    id = "wifi_deauth"
    name = "DEAUTH"
    category = "WiFi"
    icon = chr(0xF0E7)  # fa-bolt
    dependencies = [Dependency(name="aireplay-ng", required=True)]

    def __init__(self) -> None:
        self._running = False
        self._packets = 0
        self._error: str | None = None
        self._param_screen: ParamScreen | None = None
        self._ctx: Any = None

    def init(self, ctx: Any) -> None:
        self._ctx = ctx
        self._nav_init("WARN")
        self._running = False
        self._packets = 0
        self._error = None
        self._param_screen = None

    def deinit(self, ctx: Any) -> None:
        self._running = False

    def render(self, draw: ScaledDraw, img: Image.Image, theme=None) -> None:
        _t = theme or Theme()
        draw.rectangle([0, 0, img.width, img.height], fill=_t.bg)
        if self.current_view == "WARN":
            self._render_warn(draw, img, _t)
        elif self.current_view == "CONFIG":
            self._render_config(draw, img, _t)
        else:
            self._render_status(draw, img, _t)

    def on_key(self, ctx: Any, key: str) -> str | None:
        if self.current_view == "WARN":
            if key == "OK":
                self._enter_config(ctx)
            elif key == "BACK":
                return self._nav_pop()
        elif self.current_view == "CONFIG":
            return self._on_key_config(ctx, key)
        else:
            return self._on_key_status(ctx, key)
        return None

    # ------------------------------------------------------------------
    # Internal: state transitions
    # ------------------------------------------------------------------

    def _enter_config(self, ctx: Any) -> None:
        ifaces = ctx.hal.sys_net_interfaces() or ["wlan0mon"]
        default_iface = ifaces[0] if ifaces else "wlan0mon"

        self._param_screen = ParamScreen(
            title="Deauth",
            params=[
                ParamDef(
                    key="bssid", label="AP MAC", type="string", default="",
                    description="Target AP BSSID (empty = broadcast)",
                ),
                ParamDef(
                    key="client", label="Client", type="string", default="",
                    description="Client MAC for targeted deauth (empty = all)",
                ),
                ParamDef(
                    key="count", label="Count", type="int", default=0,
                    min=0, max=9999,
                    description="Packets to send (0 = continuous)",
                ),
                ParamDef(
                    key="iface", label="Iface", type="iface",
                    default=default_iface, choices=ifaces,
                    description="Monitor-mode interface",
                ),
            ],
        )
        self._nav_push("CONFIG")

    def _on_key_config(self, ctx: Any, key: str) -> str | None:
        if self._param_screen is None:
            return None
        result = self._param_screen.on_key(key)
        if result == "RUN":
            self._nav_push("STATUS")
            self._running = True
            self._packets = 0
            self._error = None
            threading.Thread(target=self._attack_worker, daemon=True).start()
        elif result == "BACK" or key == "BACK":
            return self._nav_pop()
        return None

    def _on_key_status(self, ctx: Any, key: str) -> str | None:
        if key == "OK":
            if self._running:
                self._running = False
            else:
                return self._nav_pop()
        elif key == "BACK":
            self._running = False
            return self._nav_pop()
        return None

    # ------------------------------------------------------------------
    # argv construction (testable without running a thread)
    # ------------------------------------------------------------------

    def _build_argv(self) -> list[str]:
        if self._param_screen is None:
            return []
        v = self._param_screen.values
        bssid = str(v.get("bssid", "")).strip() or "FF:FF:FF:FF:FF:FF"
        client = str(v.get("client", "")).strip()
        count = str(v.get("count", 0))
        iface = str(v.get("iface", "wlan0mon"))

        argv = ["aireplay-ng", "--deauth", count, "-a", bssid]
        if client:
            argv += ["-c", client]
        argv.append(iface)
        return argv

    # ------------------------------------------------------------------
    # Worker thread
    # ------------------------------------------------------------------

    def _attack_worker(self) -> None:
        argv = self._build_argv()
        try:
            while self._running:
                code, out = self._ctx.hal.sys_exec(argv)
                self._packets += out.count("DeAuth")
                if code != 0:
                    break
        except Exception as e:
            self._error = str(e)
        finally:
            self._running = False

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------

    def _render_header(self, draw: ScaledDraw, img: Image.Image, title: str, _t: Theme) -> None:
        font = _default_font(_t.font_size_xs)
        draw.rectangle([0, 0, img.width, _HEADER_H], fill=_t.status_bg)
        draw.text((4, 3), title, fill=_t.accent, font=font)

    def _render_warn(self, draw: ScaledDraw, img: Image.Image, _t: Theme) -> None:
        font_sm = _default_font(_t.font_size_xs)
        self._render_header(draw, img, "DEAUTH", _t)
        y = _HEADER_H + 6
        for i, line in enumerate(_WARN_LINES):
            if not line:
                y += 8
                continue
            color = WARNING if i == 0 else _t.fg
            draw.text((4, y), line, fill=color, font=font_sm)
            y += 13
        render_key_hints(draw, img, [("OK", "I understand"), ("BACK", "Exit")])

    def _render_config(self, draw: ScaledDraw, img: Image.Image, _t: Theme) -> None:
        self._render_header(draw, img, "DEAUTH", _t)
        if self._param_screen is not None:
            self._param_screen.render(draw, img, _t)

    def _render_status(self, draw: ScaledDraw, img: Image.Image, _t: Theme) -> None:
        font_sm = _default_font(_t.font_size_xs)
        self._render_header(draw, img, "DEAUTH", _t)

        y = _HEADER_H + 6
        status_color = INFO if self._running else _t.muted
        status_text = "RUNNING" if self._running else "STOPPED"
        draw.text((4, y), f"Status: {status_text}", fill=status_color, font=font_sm)
        y += 14

        if self._param_screen:
            v = self._param_screen.values
            bssid = str(v.get("bssid", "")).strip() or "FF:FF:FF:FF:FF:FF"
            client = str(v.get("client", "")).strip()
            iface = str(v.get("iface", ""))
            draw.text((4, y), f"AP:     {bssid}", fill=_t.fg, font=font_sm)
            y += 13
            if client:
                draw.text((4, y), f"Client: {client}", fill=_t.fg, font=font_sm)
                y += 13
            draw.text((4, y), f"Iface:  {iface}", fill=_t.muted, font=font_sm)
            y += 13

        draw.text((4, y), f"Packets: {self._packets}", fill=SUCCESS, font=font_sm)
        y += 13

        if self._error:
            draw.text((4, y), f"ERR: {self._error[:44]}", fill=ERROR, font=font_sm)

        hint = [("OK", "Stop")] if self._running else [("OK", "Back")]
        render_key_hints(draw, img, hint, text_color=_t.muted)
