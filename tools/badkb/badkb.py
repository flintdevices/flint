"""BadKB: run DuckyScript payloads over the USB HID gadget (/dev/hidg0).

Requires the CardputerZero's Host/Slave USB switch (left side) in Slave
position and a cable in the right-side USB-C port — see
docs/cardputer/hardware-cardputerzero.md. Everything else about this tool's
screen flow mirrors tools/rf/subghz.py's Home -> Browse -> Download pattern.
"""
from __future__ import annotations

import threading
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

from flint.core.i18n import N_, tr
from flint.core.tool import flint_tool
from flint.ui.key_hints import ACTION_BAR_H, HINT_H, render_action_bar, render_key_hints
from flint.ui.primitives import HEADER_H, draw_alert, draw_tool_header
from flint.ui.theme import Theme
from pixie.keys import KEY1
from pixie.screens.file_browser_screen import FileBrowserScreen
from pixie.screens.list_menu_screen import ListItem, ListMenuScreen
from pixie.widgets import Modal, ProgressBar, RadarPulse, StepTracker
from tools.badkb import _ducky, _payloaddb
from tools.badkb._config import BadKbConfigStore
from tools.badkb._library import PayloadLibrary

_HOME, _BROWSE, _DOWNLOAD, _RUN = "home", "browse", "download", "run"
_DL_STEPS = [N_("List"), N_("Download"), N_("Done")]
_PAD_X, _PAD_Y, _STEPS_H = 4, 4, 30
_ANIM_PERIOD_S = 1.4


def _anim_phase() -> float:
    """0..1 animation phase from the wall clock — never from sleep() in render()."""
    return (time.monotonic() % _ANIM_PERIOD_S) / _ANIM_PERIOD_S


@flint_tool
class BadKbTool:
    id = "badkb"
    name = N_("BadKB")
    category = N_("BadKB")
    icon = ""  # fa-keyboard
    help_text = N_("""# BadKB
Runs DuckyScript payloads as a USB keyboard against a connected host.

# Hardware setup (required)
Flip the Host/Slave switch on the left side of the device to Slave, then
connect a USB-C cable to the RIGHT-side port. The left ports, USB-A, and
Ethernet go offline while in Slave mode — that's expected.

# Controls
OK       Open a payload / run it
4        Saved: Download/Update the community payload library
ESC      Back / stop a running payload
h        This help
""")

    def __init__(self, library: PayloadLibrary | None = None) -> None:
        self._lib = library or PayloadLibrary()
        self._ctx: Any = None
        self._lock = threading.Lock()
        self._gen = 0
        self._screen = _HOME
        self._sel = 0
        self._home_items = [ListItem(label=tr("Payloads"))]
        self._home_menu: ListMenuScreen
        self._refresh_home_item()
        self._browse_screen = FileBrowserScreen(
            root=self._lib.user_root, on_select=self._open_payload, mode="file",
            filter=None, title=tr("Payloads"), bounded=True)
        self._modal: Modal | None = None
        self._notice: str | None = None
        self._notice_variant = "error"
        self._dl: dict[str, Any] = {"state": "confirm", "stage": "", "done": 0,
                                     "total": None, "files": 0, "error": None}
        self._running = False
        self._run_path: Path | None = None
        self._run_progress = (0, 0)   # (lines done, lines total)

    # ------------------------------------------------------------------ #
    # Contract                                                            #
    # ------------------------------------------------------------------ #

    def init(self, ctx: Any) -> None:
        self._orphan()
        self._ctx = ctx
        self._screen, self._sel, self._modal, self._notice = _HOME, 0, None, None
        self._refresh_home_item()
        # Binds the USB HID gadget to its UDC (ADR-0041) — a privileged helper
        # call, so it runs off the main loop to keep init() under 16ms. Only
        # matters on real hardware; best-effort (e.g. emulator/mock has no
        # gadget, Host-mode switch has no UDC to bind to).
        threading.Thread(target=self._bind_gadget, daemon=True).start()

    def _bind_gadget(self) -> None:
        try:
            self._ctx.hal.hid_bind_gadget()
        except Exception:
            pass

    def _refresh_home_item(self) -> None:
        if self._lib.has_database():
            sub, badge = tr("Your scripts plus the community library"), tr("DB")
        else:
            sub, badge = tr("Run or manage your scripts"), None
        self._home_items[0] = replace(self._home_items[0], sublabel=sub, badge=badge)
        self._home_menu = ListMenuScreen(items=self._home_items, on_select=self._home_select,
                                         module_name=tr("BadKB"))

    def deinit(self, ctx: Any) -> None:
        self._orphan()
        self._running = False
        try:
            ctx.hal.hid_unbind_gadget()
        except Exception:
            pass

    def _orphan(self) -> int:
        with self._lock:
            self._gen += 1
            return self._gen

    def _goto(self, screen: str, sel: int = 0) -> None:
        self._screen, self._sel, self._notice = screen, sel, None

    # ------------------------------------------------------------------ #
    # Input                                                               #
    # ------------------------------------------------------------------ #

    def on_key(self, ctx: Any, key: str) -> str | None:
        if self._modal is not None and self._modal.active:
            self._modal.on_key(key)
            if not self._modal.active:
                self._modal = None
            return None
        handler = {
            _HOME: self._key_home, _BROWSE: self._key_browse,
            _DOWNLOAD: self._key_download, _RUN: self._key_run,
        }[self._screen]
        return handler(key)

    def _key_home(self, key: str) -> str | None:
        self._home_menu.select(self._sel)
        result = self._home_menu.on_key(key)
        if self._screen == _HOME:
            self._sel = self._home_menu.index
        return result

    def _home_select(self, i: int) -> None:
        self._sel = i
        self._browse_screen.open_path(self._lib.user_root)
        self._goto(_BROWSE)

    def _browse_actions(self) -> list[tuple[str, Any]]:
        if self._browse_screen.cwd == self._lib.user_root:
            return [(
                tr("Update") if self._lib.has_database() else tr("Get DB"),
                self._open_download,
            )]
        return []

    def _key_browse(self, key: str) -> str | None:
        actions = self._browse_actions()
        if key == KEY1 and actions:
            actions[0][1]()
            return None
        result = self._browse_screen.on_key(key)
        if result == "BACK":
            self._goto(_HOME, 0)
        return None

    def _open_payload(self, path: Path) -> None:
        self._run_path = path
        self._run_progress = (0, 0)
        self._notice = None
        self._goto(_RUN)

    def _key_run(self, key: str) -> str | None:
        if key == "OK" and not self._running and self._run_path is not None:
            self._start_run(self._run_path)
        elif key == "BACK":
            self._running = False
            self._orphan()
            self._browse_screen.open_path(self._lib.user_root)
            self._goto(_BROWSE)
        return None

    def _start_run(self, path: Path) -> None:
        gen = self._orphan()
        self._running = True
        self._notice = None
        threading.Thread(target=self._run_worker, args=(gen, path), daemon=True).start()

    def _run_worker(self, gen: int, path: Path) -> None:
        try:
            script = path.read_text()
            lines = _ducky.parse(script)
        except (_ducky.DuckyParseError, OSError) as exc:
            with self._lock:
                if gen == self._gen:
                    self._running = False
                    self._notice, self._notice_variant = str(exc), "error"
            return
        total = len(lines)
        layout = BadKbConfigStore.load().layout
        for i, line in enumerate(lines):
            with self._lock:
                if gen != self._gen:
                    return
            if line.startswith("DELAY "):
                time.sleep(int(line.split(None, 1)[1]) / 1000.0)
            else:
                try:
                    self._ctx.hal.hid_inject(line, layout=layout)
                except PermissionError:
                    with self._lock:
                        if gen == self._gen:
                            self._running = False
                            self._notice = (
                                tr(
                                    "No permission for the HID device. If BadKB was just installed or updated, "
                                    "reboot the device once so the new permissions apply."
                                )
                            )
                            self._notice_variant = "error"
                    return
                except BlockingIOError:
                    # errno.EAGAIN: the dwc2 gadget's USB link is stuck in
                    # suspend (confirmed via DSTS.SUSPSTS on a real
                    # CardputerZero, 2026-12-08 — a known, unresolved dwc2
                    # kernel issue, not a flint one). RealHidHAL.inject()
                    # already retried and tried an automatic UDC rebind
                    # before this surfaced, so only a physical replug is
                    # left to try.
                    with self._lock:
                        if gen == self._gen:
                            self._running = False
                            self._notice = (
                                tr(
                                    "The USB connection is stuck (a known Pi USB quirk). "
                                    "Unplug and replug the cable, then try again."
                                )
                            )
                            self._notice_variant = "error"
                    return
                except OSError as exc:
                    with self._lock:
                        if gen == self._gen:
                            self._running = False
                            self._notice = tr(
                                "HID device unavailable: {error}"
                            ).format(error=exc)
                            self._notice_variant = "error"
                    return
            with self._lock:
                if gen == self._gen:
                    self._run_progress = (i + 1, total)
        with self._lock:
            if gen == self._gen:
                self._running = False

    # --- download ------------------------------------------------------

    def _open_download(self) -> None:
        self._dl = {"state": "confirm", "stage": "", "done": 0, "total": None,
                    "files": 0, "error": None}
        self._goto(_DOWNLOAD)

    def _key_download(self, key: str) -> str | None:
        state = self._dl["state"]
        if key == "BACK":
            self._orphan()
            if state == "running":
                self._dl["state"] = "confirm"
                return None
            self._browse_screen.open_path(self._lib.user_root)
            self._goto(_BROWSE)
        elif key == "OK" and state in ("confirm", "error"):
            gen = self._orphan()
            self._dl = {"state": "running", "stage": "list", "done": 0, "total": None,
                        "files": 0, "error": None}
            threading.Thread(target=self._download_worker, args=(gen,), daemon=True).start()
        elif key == "OK" and state == "done":
            self._browse_screen.open_path(self._lib.user_root)
            self._goto(_BROWSE)
        return None

    def _download_worker(self, gen: int) -> None:
        def progress(stage: str, done: int, total: int | None) -> None:
            with self._lock:
                if gen == self._gen:
                    self._dl.update(stage=stage, done=done, total=total)

        try:
            count = _payloaddb.download_database(
                self._lib.db_dir, progress, should_stop=lambda: gen != self._gen)
            result: dict[str, Any] = {"state": "done", "files": count}
        except _payloaddb.Cancelled:
            return
        except _payloaddb.DownloadError as exc:
            result = {"state": "error", "error": str(exc)}
        except Exception as exc:  # noqa: BLE001 — never leave the screen stuck on "running"
            result = {"state": "error", "error": str(exc) or type(exc).__name__}
        with self._lock:
            if gen == self._gen:
                self._dl.update(result)
                if result["state"] == "done":
                    self._refresh_home_item()

    # ------------------------------------------------------------------ #
    # Render                                                              #
    # ------------------------------------------------------------------ #

    def render(self, c, img, theme=None) -> None:
        t = theme or Theme()
        w, h = img.width, img.height
        c.rectangle([(0, 0), (w, h)], fill=t.bg)
        draw_tool_header(c, img, tr("BADKB"), title_color=t.accent, bg_color=t.status_bg)
        top = HEADER_H + _PAD_Y
        actions = self._browse_actions() if self._screen == _BROWSE else []
        labels = [label for label, _ in actions]
        footer_reserve = ACTION_BAR_H + 1 if labels else HINT_H + _PAD_Y
        body = (_PAD_X, top, w - 2 * _PAD_X, h - footer_reserve - top)
        {
            _HOME: self._render_home, _BROWSE: self._render_browse,
            _DOWNLOAD: self._render_download, _RUN: self._render_run,
        }[self._screen](c, img, t, body)
        if labels:
            caps = getattr(self._ctx, "capabilities", None)
            render_action_bar(c, img, labels,
                              base_centers=caps.action_slot_centers if caps else None,
                              key_labels=caps.action_slot_key_labels if caps else None)
        elif self._screen != _HOME:
            render_key_hints(c, img, hints=[("ESC", tr("Back"))], text_color=t.muted)
        if self._modal is not None and self._modal.active:
            self._modal.render(c, img)

    def _render_home(self, c, img, t, body) -> None:
        self._home_menu.select(self._sel)
        self._home_menu.render(c, img, replace(t, status_bar_h=HEADER_H))

    def _render_browse(self, c, img, t, body) -> None:
        self._browse_screen.render(c, img, replace(t, status_bar_h=HEADER_H),
                                   hints=[("OK", tr("Open")), ("ESC", tr("Back"))],
                                   actions=[label for label, _ in self._browse_actions()] or None)

    def _render_download(self, c, img, t, body) -> None:
        x, y, w, h = body
        d = self._dl
        step = {"confirm": 0, "error": 0, "done": 2}.get(
            d["state"], 1 if d["stage"] == "download" else 0)
        StepTracker([tr(label) for label in _DL_STEPS], step).render(
            c, img, (x, y, w, _STEPS_H))
        y += _STEPS_H
        remaining = max(18, h - _STEPS_H)
        if d["state"] == "confirm":
            draw_alert(img, (x, y, x + w, y + remaining),
                      tr("Press OK to download the community payload library."), draw=c,
                      variant="info")
        elif d["state"] == "running":
            frac = (d["done"] / d["total"]) if d["total"] else 0.0
            ProgressBar(fraction=frac).render(c, img, (x, y, w, 10))
            stage = tr("list") if d["stage"] == "list" else tr("download")
            if d["total"]:
                progress = tr("{stage}: {done}/{total}").format(
                    stage=stage, done=d["done"], total=d["total"])
            else:
                progress = tr("{stage}: {done}").format(stage=stage, done=d["done"])
            c.text((x, y + 14), progress, fill=t.muted)
            RadarPulse(phase=_anim_phase()).render(c, img, (x, y + 28, w, remaining - 28))
        elif d["state"] == "done":
            draw_alert(img, (x, y, x + w, y + remaining),
                      tr("Downloaded files: {files}. Press OK.").format(files=d["files"]),
                      draw=c, variant="success")
        elif d["state"] == "error":
            draw_alert(img, (x, y, x + w, y + remaining),
                       d["error"] or tr("Download failed."),
                       draw=c, variant="error")

    def _render_run(self, c, img, t, body) -> None:
        x, y, w, h = body
        name = self._run_path.name if self._run_path else ""
        c.text((x, y), name, fill=t.fg)
        name_h = 20
        if self._notice:
            draw_alert(img, (x, y + name_h, x + w, y + h), self._notice, draw=c,
                      variant=self._notice_variant)
            return
        if self._running:
            done, total = self._run_progress
            frac = (done / total) if total else 0.0
            bar_y = y + name_h
            ProgressBar(fraction=frac).render(c, img, (x, bar_y, w, 10))
            progress = (
                tr("Sending key {done}/{total}").format(done=done, total=total)
                if total else tr("Sending keystrokes…")
            )
            c.text((x, bar_y + 14), progress, fill=t.muted)
            pulse_top = bar_y + 30
            if h - (pulse_top - y) > 12:
                RadarPulse(phase=_anim_phase()).render(c, img, (x, pulse_top, w, h - (pulse_top - y)))
        else:
            draw_alert(img, (x, y + name_h, x + w, y + h),
                      tr(
                          "Connect a cable to the RIGHT USB-C port and flip the USB switch to Slave. "
                          "Press OK to run."
                      ), draw=c, variant="info")
