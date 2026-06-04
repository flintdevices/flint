import subprocess
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from PIL import Image

from flint.core.dependency import Dependency
from flint.core.nav_mixin import NavigationMixin
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import (
    VOID, BG_SECONDARY, STONE_700,
    TEXT_PRIMARY, TEXT_MUTED,
    CYAN_500, SUCCESS, WARNING, ERROR, INFO,
    TEXT_SIZE,
)
from flint.ui.key_hints import render_key_hints
from flint.ui.screens.param_screen import ParamScreen, ParamDef

_HEADER_H = 18
_PAD_X = 4
_PAD_Y = 2
_FOOTER_H = 14

_LOOT_DIR = Path("/root/loot/Handshakes")
_LOOT_DIR_FALLBACK = Path.home() / "loot" / "Handshakes"

_WARN_LINES = [
    "LEGAL WARNING",
    "",
    "Capturing handshakes and sending",
    "deauth frames may be illegal",
    "without explicit authorization.",
    "Use only on networks you own.",
]


@flint_tool
class HandshakeCapture(NavigationMixin):
    id = "handshake_capture"
    name = "Handshake Capture"
    category = "WiFi"
    icon = chr(0xF1EB)  # fa-wifi
    dependencies = [
        Dependency(name="airodump-ng", required=True),
        Dependency(name="aireplay-ng", required=False),
    ]

    def __init__(self) -> None:
        self._running = False
        self._error: str | None = None
        self._param_screen: ParamScreen | None = None
        self._ctx: Any = None
        self._status = ""
        self._eapol_count = 0
        self._cap_file: str | None = None
        self._airodump_proc: subprocess.Popen | None = None  # type: ignore[type-arg]
        self._stop_event = threading.Event()

    def init(self, ctx: Any) -> None:
        self._ctx = ctx
        self._nav_init("WARN")
        self._running = False
        self._error = None
        self._status = ""
        self._eapol_count = 0
        self._cap_file = None
        self._stop_event.clear()

    def deinit(self, ctx: Any) -> None:
        self._running = False
        self._stop_event.set()
        if self._airodump_proc is not None:
            try:
                self._airodump_proc.terminate()
            except Exception:
                pass
            self._airodump_proc = None

    def render(self, draw: ScaledDraw, img: Image.Image, theme=None) -> None:
        draw.rectangle([(0, 0), (img.width, img.height)], fill=VOID)
        if self.current_view == "WARN":
            self._render_warn(draw, img)
        elif self.current_view == "CONFIG":
            self._render_config(draw, img)
        else:
            self._render_capture(draw, img)

    def on_key(self, ctx: Any, key: str) -> str | None:
        if self.current_view == "WARN":
            if key == "OK":
                self._enter_config(ctx)
            elif key == "BACK":
                return self._nav_pop()
        elif self.current_view == "CONFIG":
            return self._on_key_config(ctx, key)
        else:
            self._on_key_capture(ctx, key)
        return None

    # ------------------------------------------------------------------
    # argv construction (testable without running threads)
    # ------------------------------------------------------------------

    def _build_airodump_argv(self) -> list[str]:
        if self._param_screen is None:
            return []
        v = self._param_screen.values
        iface = str(v.get("iface", "wlan0mon"))
        bssid = str(v.get("bssid", "")).strip()
        channel = v.get("channel", 0)
        prefix = str(v.get("write_prefix", "")).strip()

        argv = ["airodump-ng", "--output-format", "cap"]
        if bssid:
            argv += ["--bssid", bssid]
        if channel and int(channel) > 0:
            argv += ["-c", str(int(channel))]
        if prefix:
            argv += ["-w", prefix]
        argv.append(iface)
        return argv

    def _build_deauth_argv(self) -> list[str]:
        if self._param_screen is None:
            return []
        v = self._param_screen.values
        iface = str(v.get("iface", "wlan0mon"))
        bssid = str(v.get("bssid", "")).strip()

        argv = ["aireplay-ng", "--deauth", "5", "-a", bssid or "FF:FF:FF:FF:FF:FF", iface]
        return argv

    # ------------------------------------------------------------------
    # State transitions
    # ------------------------------------------------------------------

    def _enter_config(self, ctx: Any) -> None:
        ifaces = ctx.hal.sys_net_interfaces() or ["wlan0mon"]
        default_iface = ifaces[0] if ifaces else "wlan0mon"
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        default_prefix = str(_LOOT_DIR / f"hs_{ts}")

        self._param_screen = ParamScreen(
            title="Handshake",
            params=[
                ParamDef(
                    key="bssid", label="AP BSSID", type="string", default="",
                    description="Target AP BSSID (required)",
                ),
                ParamDef(
                    key="channel", label="Channel", type="int", default=0,
                    min=0, max=14,
                    description="AP channel (0 = all)",
                ),
                ParamDef(
                    key="deauth", label="Deauth", type="bool", default=True,
                    description="Send deauth to force re-association",
                ),
                ParamDef(
                    key="iface", label="Iface", type="iface",
                    default=default_iface, choices=ifaces,
                    description="Monitor-mode interface",
                ),
                ParamDef(
                    key="write_prefix", label="Save As", type="string",
                    default=default_prefix,
                    description="Output .cap file prefix",
                ),
            ],
        )
        self._nav_push("CONFIG")

    def _on_key_config(self, ctx: Any, key: str) -> str | None:
        if self._param_screen is None:
            return None
        if key == "BACK":
            return self._nav_pop()
        result = self._param_screen.on_key(key)
        if result == "RUN":
            self._start_capture(ctx)
        return None

    def _on_key_capture(self, ctx: Any, key: str) -> None:
        if key in ("OK", "BACK"):
            self._running = False
            self._stop_event.set()
            self._nav_pop()

    # ------------------------------------------------------------------
    # Worker
    # ------------------------------------------------------------------

    def _start_capture(self, ctx: Any) -> None:
        self._nav_push("CAPTURE")
        self._running = True
        self._error = None
        self._status = "Starting airodump-ng..."
        self._eapol_count = 0
        self._stop_event.clear()
        threading.Thread(target=self._capture_worker, daemon=True).start()

    def _capture_worker(self) -> None:
        try:
            try:
                _LOOT_DIR.mkdir(parents=True, exist_ok=True)
                loot_dir = _LOOT_DIR
            except PermissionError:
                _LOOT_DIR_FALLBACK.mkdir(parents=True, exist_ok=True)
                loot_dir = _LOOT_DIR_FALLBACK
            _ = loot_dir  # used implicitly via write_prefix param
            argv = self._build_airodump_argv()
            if not argv:
                self._error = "No parameters set"
                self._running = False
                return

            v = self._param_screen.values if self._param_screen else {}
            send_deauth = bool(v.get("deauth", False))
            bssid = str(v.get("bssid", "")).strip()

            self._status = "Capturing..."

            # Optional deauth burst
            if send_deauth and bssid:
                threading.Thread(
                    target=self._deauth_worker, args=(bssid,), daemon=True
                ).start()

            try:
                self._airodump_proc = subprocess.Popen(  # type: ignore[assignment]
                    argv,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                )
                # Count EAPOL lines in airodump output as a handshake proxy
                assert self._airodump_proc is not None
                assert self._airodump_proc.stdout is not None
                for raw_line in self._airodump_proc.stdout:
                    if self._stop_event.is_set():
                        break
                    line = raw_line.decode("utf-8", errors="replace")
                    if "EAPOL" in line or "WPA handshake" in line:
                        self._eapol_count += 1
                        self._status = f"Handshake! ({self._eapol_count})"
                if self._airodump_proc:
                    self._airodump_proc.wait(timeout=3)
            except FileNotFoundError:
                # Binary not installed — fall through HAL (mock will sleep)
                self._ctx.hal.sys_exec(argv)

            prefix = str(v.get("write_prefix", "")).strip()
            if prefix:
                self._cap_file = f"{prefix}-01.cap"
                self._status = f"Saved: {Path(self._cap_file).name}"
            else:
                self._status = "Done"

        except Exception as e:
            self._error = str(e)
        finally:
            self._running = False

    def _deauth_worker(self, bssid: str) -> None:
        import time
        time.sleep(2)  # let airodump-ng settle
        if self._stop_event.is_set():
            return
        argv = self._build_deauth_argv()
        try:
            self._ctx.hal.sys_exec(argv)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------

    def _render_header(self, draw: ScaledDraw, img: Image.Image, title: str) -> None:
        font = _default_font(TEXT_SIZE["xs"])
        draw.rectangle([(0, 0), (img.width, _HEADER_H)], fill=BG_SECONDARY)
        draw.text((_PAD_X, 3), title, fill=CYAN_500, font=font)

    def _render_warn(self, draw: ScaledDraw, img: Image.Image) -> None:
        font = _default_font(TEXT_SIZE["xs"])
        self._render_header(draw, img, "HANDSHAKE CAPTURE")
        y = _HEADER_H + 6
        for i, line in enumerate(_WARN_LINES):
            if not line:
                y += 6
                continue
            color = WARNING if i == 0 else TEXT_PRIMARY
            draw.text((_PAD_X, y), line, fill=color, font=font)
            y += 12
        render_key_hints(draw, img, [("OK", "Proceed"), ("BACK", "Exit")])

    def _render_config(self, draw: ScaledDraw, img: Image.Image) -> None:
        self._render_header(draw, img, "HANDSHAKE CAPTURE")
        if self._param_screen is not None:
            self._param_screen.render(draw, img)

    def _render_capture(self, draw: ScaledDraw, img: Image.Image) -> None:
        font = _default_font(TEXT_SIZE["xs"])
        self._render_header(draw, img, "HANDSHAKE CAPTURE")

        y = _HEADER_H + _PAD_Y + 4

        status_color = INFO if self._running else TEXT_MUTED
        indicator = "● " if self._running else "■ "
        draw.text((_PAD_X, y), f"{indicator}{self._status[:38]}", fill=status_color, font=font)
        y += 14

        draw.line([(_PAD_X, y), (img.width - _PAD_X, y)], fill=STONE_700)
        y += 4

        if self._param_screen:
            v = self._param_screen.values
            bssid = str(v.get("bssid", "")).strip()
            iface = str(v.get("iface", ""))
            channel = v.get("channel", 0)
            draw.text((_PAD_X, y), f"AP:    {bssid or '(any)'}", fill=TEXT_PRIMARY, font=font)
            y += 12
            draw.text((_PAD_X, y), f"Iface: {iface}", fill=TEXT_MUTED, font=font)
            y += 12
            if channel and int(channel) > 0:
                draw.text((_PAD_X, y), f"Chan:  {channel}", fill=TEXT_MUTED, font=font)
                y += 12

        draw.text(
            (_PAD_X, y),
            f"EAPOL: {self._eapol_count}",
            fill=SUCCESS if self._eapol_count > 0 else TEXT_MUTED,
            font=font,
        )
        y += 12

        if self._cap_file:
            draw.text((_PAD_X, y), f"File: {Path(self._cap_file).name[:32]}", fill=SUCCESS, font=font)
            y += 12

        if self._error:
            draw.text((_PAD_X, y), f"ERR: {self._error[:40]}", fill=ERROR, font=font)

        hint_label = "Stop" if self._running else "Back"
        render_key_hints(draw, img, [("OK", hint_label)])
