from __future__ import annotations

import threading
import time
from typing import Any, Callable

from flint.core.prefs import PrefsStore

# Non-overlapping 2.4GHz channels — this chip has no 5GHz radio. Dongle
# sources already see every channel via airodump-ng's own hopping; onboard
# nexmon has none of its own and otherwise sits on whatever channel wlan0
# last happened to be tuned to (issue #176/#182).
_HOP_CHANNELS = (1, 6, 11)
_HOP_INTERVAL_S = 1.0
# Issue #176 confirmed setting chanspec right after a capture session ends
# on this interface reproducibly hangs the SDIO bus; this is the same
# margin applied before the final nexutil -m0 in stop_onboard_channel_hop().
# Hopping *while* a capture is running (as opposed to right after one ends)
# has not been separately exercised on hardware — treat this as unverified
# until confirmed, not as equivalent to the tested case.
_POST_HOP_SETTLE_S = 3.0


def enter_monitor_mode(ctx: Any, fallback: str) -> str:
    """Turn monitor mode on for the user's configured source and return the iface to sniff on.

    Branches on Prefs.monitor_source (Wi-Fi > Settings > Monitor Setup):
    "dongle" (default) resolves and enables monitor mode on the USB adapter,
    same as calling resolve_monitor_iface() + ctx.hal.wifi_monitor_mode()
    directly. "onboard" swaps the nexmon-patched onboard chip into monitor
    mode via ctx.hal.wifi_nexmon_swap(True) and always returns "wlan0" — the
    HAL raises FlintHWUnavailableError if the nexmon firmware isn't active
    yet (the NexmonGate/MonitorSourceGate on the tool's own screen should
    have already caught that case, but this guards direct callers too).
    """
    if PrefsStore.load().monitor_source == "onboard":
        ctx.hal.wifi_nexmon_swap(True)
        return "wlan0"
    return ctx.hal.wifi_monitor_mode(resolve_monitor_iface(ctx, fallback))


def monitor_source_ready(ctx: Any) -> bool:
    """True if the user's configured monitor source (Prefs.monitor_source) is ready to use.

    For a synchronous pre-flight check (e.g. cli_run) outside of a tool's own
    background-probed gate (MonitorGate / MonitorSourceGate).
    """
    try:
        if PrefsStore.load().monitor_source == "onboard":
            return bool(ctx.hal.wifi_nexmon_fw_active())
        return ctx.hal.wifi_monitor_iface() is not None
    except Exception:
        return False


def exit_monitor_mode(ctx: Any, iface: str) -> None:
    """Turn monitor mode off for the user's configured source. Mirrors enter_monitor_mode()."""
    if PrefsStore.load().monitor_source == "onboard":
        ctx.hal.wifi_nexmon_swap(False)
    else:
        ctx.hal.wifi_disable_monitor_mode(iface)


def start_onboard_channel_hop(
    ctx: Any,
    on_error: Callable[[Exception], None],
) -> Callable[[], None]:
    """Start hopping the onboard chip across _HOP_CHANNELS; returns a stop function.

    No-op (returns a no-op stop function) unless Prefs.monitor_source is
    "onboard" — callers invoke this unconditionally right after
    enter_monitor_mode(), the same way exit_monitor_mode() mirrors
    enter_monitor_mode() regardless of source. Must only be started while
    onboard monitor mode is already active (enter_monitor_mode() does this)
    and stopped with the returned function before exit_monitor_mode()
    disables it — see _POST_HOP_SETTLE_S.
    """
    if PrefsStore.load().monitor_source != "onboard":
        return lambda: None

    stop_event = threading.Event()

    def _loop() -> None:
        while not stop_event.is_set():
            for channel in _HOP_CHANNELS:
                if stop_event.is_set():
                    return
                try:
                    ctx.hal.wifi_nexmon_set_channel(channel)
                except Exception as exc:
                    on_error(exc)
                    return
                stop_event.wait(_HOP_INTERVAL_S)

    thread = threading.Thread(target=_loop, daemon=True)
    thread.start()

    def _stop() -> None:
        stop_event.set()
        thread.join(timeout=2.0)
        time.sleep(_POST_HOP_SETTLE_S)

    return _stop


def resolve_monitor_iface(ctx: Any, fallback: str) -> str:
    """Return the HAL's best monitor-capable adapter, or `fallback`.

    `ctx.hal.wifi_monitor_iface()` is the HAL's authoritative pick (it knows
    which adapter's driver actually supports monitor mode — see
    flint/hal/base.py — onboard radios usually don't, USB dongles usually
    do), but it shells out (iw/readlink), so it must only be called from a
    background worker thread or cli_run — never from init() or render().
    `fallback` is whatever cheap heuristic (e.g. the first "wlan*" name from
    ctx.hal.sys_net_interfaces()) picked the interface so far.
    """
    try:
        return ctx.hal.wifi_monitor_iface() or fallback
    except Exception:
        return fallback
