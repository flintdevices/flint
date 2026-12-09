from __future__ import annotations

from typing import Any

from flint.core.prefs import PrefsStore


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
