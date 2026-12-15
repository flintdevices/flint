from __future__ import annotations

import threading
from typing import Any

from flint.core.prefs import PrefsStore
from flint.display.config import ScaledDraw
from flint.ui.monitor_unavailable import render_no_monitor
from flint.ui.nexmon_unavailable import render_no_nexmon


class MonitorSourceGate:
    """Live check gated by the user's Monitor Setup preference (dongle vs. onboard).

    For the 8 tools that work over either interface (see issue #299): checks
    USB-dongle presence when Prefs.monitor_source == "dongle" (the default),
    or nexmon firmware readiness on the onboard chip when "onboard". Mirrors
    MonitorGate/NexmonGate's check/blocked/on_key/render shape so a tool can
    swap one for the other with no other changes.

    Tools that only ever work over a dongle (wifi_deauth, beacon_spam,
    eapol_inject, evil_twin, wps_attack — nexmon on this chip has no
    injection) must keep using MonitorGate directly, not this gate.

    Usage in a tool:
        __init__:  self._gate = MonitorSourceGate()
        init(ctx): self._gate.check(ctx)   # always, unconditionally
        render():  if self._gate.blocked: self._gate.render(c, img, theme); return
        on_key():  if self._gate.blocked: return self._gate.on_key(ctx, key)
    """

    def __init__(self) -> None:
        self._available: bool | None = None  # None = not checked yet / checking
        self._alternate_available = False
        self._checking = False
        self._source = "dongle"

    @property
    def blocked(self) -> bool:
        """True unless the configured monitor source has just been confirmed ready."""
        return self._available is not True

    @property
    def alternate_available(self) -> bool:
        """True when the unselected monitor source is ready to use."""
        return self._alternate_available

    def check(self, ctx: Any) -> None:
        """Kick a background probe if one isn't already in flight."""
        if self._checking:
            return
        self._checking = True
        source = PrefsStore.load().monitor_source
        self._source = source

        def _probe() -> None:
            try:
                if source == "onboard":
                    available = bool(ctx.hal.wifi_nexmon_fw_active())
                else:
                    available = ctx.hal.wifi_monitor_iface() is not None
            except Exception:
                available = False

            try:
                if source == "onboard":
                    alternate_available = ctx.hal.wifi_monitor_iface() is not None
                else:
                    alternate_available = bool(ctx.hal.wifi_nexmon_fw_active())
            except Exception:
                alternate_available = False
            self._available = available
            self._alternate_available = alternate_available
            self._checking = False

        threading.Thread(target=_probe, daemon=True).start()

    def on_key(self, ctx: Any, key: str) -> "str | None":
        """Handle input while blocked. Returns 'BACK' to exit, None otherwise."""
        if key == "BACK":
            return "BACK"
        if key == "OK" and not self._checking:
            self._available = None
            self.check(ctx)
        return None

    def render(self, draw: ScaledDraw, img: Any, theme: Any) -> None:
        if self._source == "onboard":
            render_no_nexmon(
                draw,
                img,
                theme,
                checking=self._checking,
                dongle_available=self._alternate_available,
            )
        else:
            render_no_monitor(
                draw,
                img,
                theme,
                checking=self._checking,
                nexmon_available=self._alternate_available,
            )
