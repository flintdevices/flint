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
# bounded capture windows and after this full settle interval.
# A 2026-12-14 hardware run on the same per-window design still wedged
# (nexutil channel 1 timed out with no kernel -110/SDIO log, and a follow-up
# status query timed out too — the firmware's command path was fully dead,
# not just slow). The wedge is intermittent and not reliably tied to a fixed
# hop count or settle time, so neither change below can prevent it; they only
# reduce how often a session issues the chanspec IOCTL that can trigger it
# (see ADR-0040 amendment).
_POST_CAPTURE_SETTLE_S = 5.0
# After this many chanspec changes in one sweep, stop hopping and keep
# listening on the last channel set instead of issuing more nexutil channel
# calls. Trades channel coverage for a bounded number of chanspec IOCTLs per
# session once a hunt runs long.
_MAX_CHANNEL_CHANGES_PER_SWEEP = 60
# A 2026-12-15 hardware run wedged on the *second* channel change (well under
# the cap above) when driven through the normal on-device UI, after finding
# zero networks — worse than repeated flint-cli runs over SSH, which found
# networks for minutes before failing. The difference: flint-cli runs headless
# (NullDisplay, no render loop); the on-device UI renders up to 30 FPS, and
# FramePacer's own docstring already documents each frame costing ~40 ms of
# GIL-holding CPU on this hardware (see tools/nfc/nfc.py's identical
# ctx.ui_fps_cap use for NFC emulation, issue #225) — enough GIL contention to
# perturb this sweep's own sleep/subprocess timing right when issue #176's
# post-capture window is tightest. Capping the UI rate while this sweep runs,
# the same way NFC emulation does, frees that GIL time back to the worker
# thread; it is still only a mitigation, not a fix for the firmware wedge
# itself.
_ONBOARD_SWEEP_UI_FPS = 2.0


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
) -> None:
    """Capture each onboard channel in a bounded window, never hopping live.

    Each 2-second window owns a non-promiscuous capture socket, which closes
    before the full issue #176 settle interval and next channel change. The
    final settle also completes after stop is requested, so callers may safely
    disable monitor mode immediately after this function returns.

    After _MAX_CHANNEL_CHANGES_PER_SWEEP chanspec changes, hopping stops and
    every later window just keeps listening on the last channel set — no more
    nexutil channel calls, and no more settle waits. This bounds how many
    chanspec IOCTLs one sweep can issue; it does not fix the underlying
    intermittent firmware wedge (see the constant's docstring above).

    Caps ctx.ui_fps_cap to _ONBOARD_SWEEP_UI_FPS for as long as this function
    runs (restored to None in all cases, mirroring tools/nfc/nfc.py's
    emulation throttle) so the main render loop's GIL-holding frames contend
    less with this sweep's own timing-sensitive sleeps and subprocess calls.
    """
    channel_index = 0
    channel_changes = 0
    hopping = True
    ctx.ui_fps_cap = _ONBOARD_SWEEP_UI_FPS
    try:
        while not stop_flag():
            if hopping:
                try:
                    ctx.hal.wifi_nexmon_set_channel(_ONBOARD_CHANNELS[channel_index])
                except Exception as exc:
                    on_error(exc)
                    return
                channel_changes += 1
                if channel_changes >= _MAX_CHANNEL_CHANGES_PER_SWEEP:
                    hopping = False
                if stop_flag():
                    return

            with ctx.hal.wifi_beacon_capture_session(interface, on_beacon, stop_flag) as capture_window:
                capture_window(_ONBOARD_SNIFF_WINDOW_S)

            if not hopping:
                continue

            time.sleep(_POST_CAPTURE_SETTLE_S)
            if stop_flag():
                return
            channel_index = (channel_index + 1) % len(_ONBOARD_CHANNELS)
    finally:
        ctx.ui_fps_cap = None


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
