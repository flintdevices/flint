"""Monitor view for the Settings hub.

Folds the old Monitor Mode tool into the Settings tool: pick the source
(onboard nexmon or USB dongle), pick an adapter, toggle monitor/managed.

The hub owns probing; this view receives a snapshot and never calls
wifi_nexmon_active() itself. See ADR-0033 and ADR-0035.
"""
from __future__ import annotations
from flint.core.i18n import tr

import threading
from typing import Any, Callable

from flint.core.prefs import PrefsStore
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import ERROR, SUCCESS
from flint.ui.key_hints import ACTION_BAR_H, render_action_bar
from flint.ui.theme import Theme
from pixie.keys import KEY1, KEY2, KEY3

_ROW_H = 11


class MonitorView:
    def __init__(self) -> None:
        self._cursor = 0
        self._busy = False
        self._error: str | None = None
        self._lock = threading.Lock()
        self._pending: list[tuple[str | None, bool]] = []
        self._closed = False

    def reset(self) -> None:
        self._cursor = 0
        self._busy = False
        self._error = None
        self._closed = False
        with self._lock:
            self._pending.clear()

    def close(self) -> None:
        self._closed = True
        with self._lock:
            self._pending.clear()

    @property
    def busy(self) -> bool:
        return self._busy

    def _post(self, error: str | None, success: bool) -> None:
        with self._lock:
            if not self._closed:
                self._pending.append((error, success))

    def _drain(self) -> None:
        with self._lock:
            pending, self._pending = self._pending, []
        for error, _ok in pending:
            self._busy = False
            self._error = error

    # ------------------------------------------------------------------
    # Input
    # ------------------------------------------------------------------

    def on_key(self, ctx: Any, key: str, state: dict, refresh: Callable[[], None]) -> str | None:
        self._drain()
        if key == "BACK":
            return "POP"
        if key == KEY1:
            prefs = PrefsStore.load()
            prefs.monitor_source = "onboard" if prefs.monitor_source == "dongle" else "dongle"
            PrefsStore.save(prefs)
            self._error = None
            refresh()
            return None
        if key == KEY2:
            refresh()
            return None
        if key == KEY3:
            return "FIRM"

        if state.get("radio_busy"):
            return None

        if state.get("source_pref") == "onboard":
            # Nexmon monitor mode belongs to the capture session. Generic
            # iw helpers must never switch the onboard interface.
            return None

        ifaces = state.get("interfaces") or []
        if not ifaces:
            return None
        if key == "UP":
            self._cursor = max(0, self._cursor - 1)
        elif key == "DOWN":
            self._cursor = min(len(ifaces) - 1, self._cursor + 1)
        elif key in ("OK", "LEFT", "RIGHT"):
            self._cursor = min(self._cursor, len(ifaces) - 1)
            self._toggle(ctx, ifaces[self._cursor], refresh)
        return None

    def _toggle(self, ctx: Any, iface: dict, refresh: Callable[[], None]) -> None:
        if self._busy or self._closed:
            return
        if iface.get("usb") is not True:
            return
        name = iface.get("name")
        if not name:
            return
        target = "managed" if iface.get("mode") == "monitor" else "monitor"
        self._busy = True
        self._error = None

        def _run() -> None:
            try:
                if target == "monitor":
                    ctx.hal.wifi_monitor_mode(name)
                else:
                    ctx.hal.wifi_disable_monitor_mode(name)
            except Exception as e:
                self._post(str(e), False)
            else:
                self._post(None, True)
                refresh()

        threading.Thread(target=_run, daemon=True).start()

    # ------------------------------------------------------------------
    # Render
    # ------------------------------------------------------------------

    def render(self, c: ScaledDraw, img, theme: Theme | None, state: dict) -> None:
        self._drain()
        _t = theme or Theme()
        x = _t.padding_x
        y = _t.status_bar_h + _t.padding_y
        font_xs = _default_font(_t.font_size_xs)

        source = state.get("source_pref", "dongle")
        fw_active = bool(state.get("fw_active"))
        pending = bool(state.get("pending_reboot"))
        monitor_on = state.get("monitor_on")
        monitor_probed = bool(state.get("monitor_probed"))
        ifaces = state.get("interfaces") or []
        if self._cursor >= len(ifaces):
            self._cursor = max(0, len(ifaces) - 1)

        header = tr('ONBOARD (NEXMON)') if source == "onboard" else tr('USB DONGLE')
        c.text((x, y), header, fill=_t.accent, font=font_xs)
        if not monitor_probed:
            badge = tr('checking')
            badge_color = _t.muted
        elif source == "onboard":
            badge = tr('active') if fw_active else (tr('reboot') if pending else tr('off'))
            badge_color = SUCCESS if fw_active else (_t.muted if pending else ERROR)
        else:
            badge = tr('detected') if ifaces else tr('no adapter')
            badge_color = SUCCESS if ifaces else _t.muted
        try:
            header_w = int(c.textlength(header, font=font_xs))
        except Exception:
            header_w = len(header) * 6
        c.text((x + header_w + 6, y), tr('[ {badge} ]').format(badge=badge), fill=badge_color, font=font_xs)
        y += 12

        if self._error:
            c.text((x + 4, y), self._error[:48], fill=ERROR, font=font_xs)
            y += _ROW_H
        elif state.get("error"):
            c.text((x + 4, y), str(state["error"])[:48], fill=ERROR, font=font_xs)
            y += _ROW_H
        elif state.get("radio_busy"):
            c.text((x + 4, y), tr('Radio updating...'), fill=_t.muted, font=font_xs)
            y += _ROW_H
        elif not monitor_probed:
            c.text((x + 4, y), tr('Checking monitor status...'), fill=_t.muted, font=font_xs)
            y += _ROW_H
        elif source == "onboard":
            if fw_active:
                if monitor_on is None:
                    detail = tr('wlan0 · monitor status unavailable')
                else:
                    detail = tr('wlan0 · monitor on') if monitor_on else tr('wlan0 · monitor off')
                c.text((x + 4, y), detail, fill=_t.muted, font=font_xs)
            elif pending:
                c.text((x + 4, y), tr('firmware copied — reboot to activate'), fill=_t.muted, font=font_xs)
            else:
                c.text((x + 4, y), tr('activate in Firm, then reboot'), fill=_t.muted, font=font_xs)
            y += _ROW_H
        else:
            y += 1

        c.line([(x, y), (img.width - x, y)], fill=_t.muted, width=1)
        y += 4

        if source == "onboard":
            c.text(
                (x + 4, y),
                tr('Monitor mode is per capture tool'),
                fill=_t.muted, font=font_xs,
            )
        elif not monitor_probed:
            c.text(
                (x + 4, y),
                tr('Checking USB adapters...'),
                fill=_t.muted, font=font_xs,
            )
        elif not ifaces:
            c.text(
                (x + 4, y),
                tr('plug in a dongle — detected automatically'),
                fill=_t.muted, font=font_xs,
            )
        else:
            for i, iface in enumerate(ifaces):
                if y > img.height - ACTION_BAR_H - _ROW_H:
                    break
                name = iface.get("name", "?")
                usb = " USB" if iface.get("usb") else ""
                mode = iface.get("mode", "?")
                marker = "▶" if i == self._cursor else " "
                line = f"{marker} {name}{usb} · {mode}"
                if i == self._cursor and self._busy:
                    line += " …"
                color = _t.accent if i == self._cursor else _t.muted
                c.text((x, y), line[:48], fill=color, font=font_xs)
                y += _ROW_H

        render_action_bar(
            c, img, [tr('Source'), tr('Detect'), tr('Firm')],
            base_centers=state.get("slot_centers"),
            key_labels=state.get("slot_key_labels"),
        )
