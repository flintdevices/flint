import random
import string
import tempfile
import threading
from pathlib import Path
from typing import Any

from PIL import Image

from flint.core.dependency import Dependency
from flint.core.nav_mixin import NavigationMixin
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import (
    VOID, BG_SECONDARY,
    CYAN_500, ERROR, SUCCESS, WARNING, INFO, TEXT_PRIMARY, TEXT_MUTED,
    TEXT_SIZE,
)
from flint.ui.screens.param_screen import ParamScreen, ParamDef
from flint.ui.key_hints import render_key_hints

_ASSETS = Path(__file__).parent / "assets"
_HEADER_H = 18

_WARN_LINES = [
    "AUTHORIZED USE ONLY",
    "",
    "Use only in lab environments",
    "or on networks you own or have",
    "explicit written permission",
    "to test. Unauthorized use is illegal.",
]


@flint_tool
class BeaconSpam(NavigationMixin):
    id = "beacon_spam"
    name = "BEACON SPAM"
    category = "WiFi"
    icon = chr(0xF519)  # fa-broadcast-tower
    dependencies = [Dependency(name="mdk4", required=True)]

    def __init__(self) -> None:
        self._running = False
        self._beacons = 0
        self._error: str | None = None
        self._param_screen: ParamScreen | None = None
        self._ctx: Any = None
        self._worker_thread: threading.Thread | None = None
        self._tmp_ssid_file: str | None = None

    def init(self, ctx: Any) -> None:
        self._ctx = ctx
        self._nav_init("WARN")
        self._running = False
        self._beacons = 0
        self._error = None
        self._param_screen = None
        self._tmp_ssid_file = None

    def deinit(self, ctx: Any) -> None:
        self._running = False

    def render(self, draw: ScaledDraw, img: Image.Image, theme=None) -> None:
        draw.rectangle([0, 0, img.width, img.height], fill=VOID)
        if self.current_view == "WARN":
            self._render_warn(draw, img)
        elif self.current_view == "CONFIG":
            self._render_config(draw, img)
        else:
            self._render_status(draw, img)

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
    # State transitions
    # ------------------------------------------------------------------

    def _enter_config(self, ctx: Any) -> None:
        ifaces = ctx.hal.sys_net_interfaces() or ["wlan0mon"]
        default_iface = ifaces[0] if ifaces else "wlan0mon"

        self._nav_push("CONFIG")
        self._param_screen = ParamScreen(
            title="Beacon Spam",
            params=[
                ParamDef(
                    key="mode", label="Mode", type="enum",
                    default="funny",
                    choices=["funny", "rickroll", "random"],
                    description="SSID preset to broadcast",
                ),
                ParamDef(
                    key="channel", label="Channel", type="int",
                    default=6, min=1, max=13,
                    description="802.11 channel (1-13)",
                ),
                ParamDef(
                    key="iface", label="Iface", type="iface",
                    default=default_iface, choices=ifaces,
                    description="Monitor-mode interface",
                ),
            ],
        )
        self._active = "CONFIG"

    def _on_key_config(self, ctx: Any, key: str) -> str | None:
        if self._param_screen is None:
            return None
        result = self._param_screen.on_key(key)
        if result == "RUN":
            self._nav_push("STATUS")
            self._running = True
            self._beacons = 0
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
    # argv construction (testable without running mdk4)
    # ------------------------------------------------------------------

    def _build_argv(self, iface: str, channel: int, ssid_file: str) -> list[str]:
        return ["mdk4", iface, "b", "-f", ssid_file, "-c", str(channel)]

    def _build_ssid_file(self, mode: str) -> str:
        if mode == "funny":
            content = (_ASSETS / "beacon_funny.txt").read_text()
        elif mode == "rickroll":
            content = (_ASSETS / "beacon_rickroll.txt").read_text()
        else:
            lines = [
                "".join(random.choices(string.ascii_letters + string.digits, k=random.randint(6, 16)))
                for _ in range(30)
            ]
            content = "\n".join(lines)

        tmp = tempfile.NamedTemporaryFile(
            mode="w", suffix=".txt", delete=False, prefix="flint_beacon_"
        )
        tmp.write(content)
        tmp.flush()
        self._tmp_ssid_file = tmp.name
        tmp.close()
        return self._tmp_ssid_file

    # ------------------------------------------------------------------
    # Worker thread
    # ------------------------------------------------------------------

    def _attack_worker(self) -> None:
        try:
            if self._param_screen is None:
                return
            v = self._param_screen.values
            mode = str(v.get("mode", "funny"))
            channel = int(v.get("channel", 6))
            iface = str(v.get("iface", "wlan0mon"))

            ssid_file = self._build_ssid_file(mode)
            argv = self._build_argv(iface=iface, channel=channel, ssid_file=ssid_file)

            while self._running:
                code, out = self._ctx.hal.sys_exec(argv)
                self._beacons += 1
                if code != 0:
                    self._error = f"mdk4 exit {code}"
                    break
        except Exception as e:
            self._error = str(e)
        finally:
            self._running = False

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------

    def _render_header(self, draw: ScaledDraw, img: Image.Image, title: str) -> None:
        font = _default_font(TEXT_SIZE["xs"])
        draw.rectangle([0, 0, img.width, _HEADER_H], fill=BG_SECONDARY)
        draw.text((4, 3), title, fill=CYAN_500, font=font)

    def _render_warn(self, draw: ScaledDraw, img: Image.Image) -> None:
        font_sm = _default_font(TEXT_SIZE["xs"])
        self._render_header(draw, img, "BEACON SPAM")
        y = _HEADER_H + 6
        for i, line in enumerate(_WARN_LINES):
            if not line:
                y += 8
                continue
            color = WARNING if i == 0 else TEXT_PRIMARY
            draw.text((4, y), line, fill=color, font=font_sm)
            y += 13
        render_key_hints(draw, img, [("OK", "I understand"), ("BACK", "Exit")])

    def _render_config(self, draw: ScaledDraw, img: Image.Image) -> None:
        self._render_header(draw, img, "BEACON SPAM")
        if self._param_screen is not None:
            self._param_screen.render(draw, img)

    def _render_status(self, draw: ScaledDraw, img: Image.Image) -> None:
        font_sm = _default_font(TEXT_SIZE["xs"])
        self._render_header(draw, img, "BEACON SPAM")

        y = _HEADER_H + 6
        status_color = INFO if self._running else TEXT_MUTED
        status_text = "RUNNING" if self._running else "STOPPED"
        draw.text((4, y), f"Status:  {status_text}", fill=status_color, font=font_sm)
        y += 14

        if self._param_screen:
            v = self._param_screen.values
            mode = str(v.get("mode", "funny"))
            channel = str(v.get("channel", 6))
            iface = str(v.get("iface", ""))
            draw.text((4, y), f"Mode:    {mode}", fill=TEXT_PRIMARY, font=font_sm)
            y += 13
            draw.text((4, y), f"Channel: {channel}", fill=TEXT_PRIMARY, font=font_sm)
            y += 13
            draw.text((4, y), f"Iface:   {iface}", fill=TEXT_MUTED, font=font_sm)
            y += 13

        draw.text((4, y), f"Rounds:  {self._beacons}", fill=SUCCESS, font=font_sm)
        y += 13

        if self._error:
            draw.text((4, y), f"ERR: {self._error[:44]}", fill=ERROR, font=font_sm)

        hint = [("OK", "Stop")] if self._running else [("OK", "Back")]
        render_key_hints(draw, img, hint)
