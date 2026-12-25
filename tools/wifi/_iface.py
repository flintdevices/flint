from __future__ import annotations

import time
from typing import Any, Callable

from flint.core.prefs import PrefsStore

# Non-overlapping 2.4GHz channels — this chip has no 5GHz radio. Dongle
# sources already see every channel via airodump-ng's own hopping; onboard
# nexmon has none of its own and otherwise sits on whatever channel wlan0
# last happened to be tuned to (issue #176/#182).
_ONBOARD_CHANNELS = (1, 6, 11)
# The CYW43439 can wedge SDIO if nexutil changes chanspec during a capture.
# Bound each capture, then keep the documented issue #176 margin before the
# next channel change (and before the final monitor-mode toggle).
_ONBOARD_SNIFF_WINDOW_S = 2.0
# Issue #176 confirmed setting chanspec right after a capture session ends
# on this interface reproducibly hangs the SDIO bus; this is also the margin
# applied before the final nexutil -m0.
# A 2026-12-13 hardware reproduction also wedged during continuous hopping
# while a beacon capture was open, so every channel change now happens between
# bounded capture windows and after this full settle interval (ADR-0040).
#
# Between 2026-12-14 and 2026-12-15, repeated hardware wedges on this exact
# per-window design were blamed on timing (a longer settle, a hard cap on
# chanspec changes per sweep, throttling the UI's own render loop) and none
# of those mitigations reliably prevented the wedge. The actual root cause
# was a nexmon firmware bug: wl_monitor_hook() ran the #180/#181 diagnostic
# chain-walk unconditionally on every received frame, in every monitor
# submode, including the -m1 passive mode flint always uses — a ROM-adjacent
# pointer walk the firmware's own #180 comment already documented as capable
# of hanging the chip on a bad read. Fixed upstream in
# flintdevices/nexmon@0cc66be0 (gated to MONITOR_RADIOTAP, which flint never
# uses) and validated on real hardware: a 7.5-minute headless CLI soak and an
# ~8-minute real on-device-UI run, both clean. See
# flintdevices/issues-internal#184.
#
# With the real cause fixed, the settle reverts to ADR-0040's original
# validated value and the hop-cap/UI-FPS-throttle mitigations are removed —
# they existed only to reduce exposure to a bug that no longer exists.
_POST_CAPTURE_SETTLE_S = 3.0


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


def run_onboard_channel_sweep(
    ctx: Any,
    interface: str,
    on_beacon: Callable[[dict], None],
    stop_flag: Callable[[], bool],
    on_error: Callable[[Exception], None],
    locked_channel: Callable[[], int | None] = lambda: None,
) -> None:
    """Capture each onboard channel in a bounded window, never hopping live.

    Each 2-second window owns a non-promiscuous capture socket, which closes
    before the full issue #176 settle interval and next channel change. The
    final settle also completes after stop is requested, so callers may safely
    disable monitor mode immediately after this function returns.
    """
    channel_index = 0
    current: int | None = None
    while not stop_flag():
        locked = locked_channel()
        channel = locked or _ONBOARD_CHANNELS[channel_index]
        # A locked channel is set once; fewer chanspec IOCTLs on this chip.
        if channel != current:
            try:
                ctx.hal.wifi_nexmon_set_channel(channel)
            except Exception as exc:
                on_error(exc)
                return
            current = channel
        if stop_flag():
            return

        with ctx.hal.wifi_beacon_capture_session(interface, on_beacon, stop_flag) as capture_window:
            capture_window(_ONBOARD_SNIFF_WINDOW_S)

        time.sleep(_POST_CAPTURE_SETTLE_S)
        if stop_flag():
            return
        channel_index = (channel_index + 1) % len(_ONBOARD_CHANNELS)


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
