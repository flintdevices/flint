#!/usr/bin/env python3
"""Capture representative flint screenshots via WebSocket.

Usage:
    .venv/bin/python tools/scripts/capture_screenshots.py

Output:
    docs/screenshots/1x/<slug>.png
    docs/screenshots/2x/<slug>.png
    docs/screenshots/<slug>.json
"""
from __future__ import annotations

import asyncio
import io
import json
import os
import signal
import sys
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

try:
    from websockets.asyncio.client import connect as ws_connect
except ImportError:
    from websockets.client import connect as ws_connect  # type: ignore[no-redef]

REPO_ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = REPO_ROOT / "docs" / "screenshots"
VENV_PYTHON = REPO_ROOT / ".venv" / "bin" / "python"
PORT = 8080
WS_URL_1X = f"ws://127.0.0.1:{PORT}/ws/screen"
WS_URL_2X = f"ws://127.0.0.1:{PORT}/ws/screen?scale=2"


@dataclass
class Shot:
    slug: str
    title: str
    description: str
    screen_type: str
    category: str
    tags: list[str] = field(default_factory=list)


# Each entry: (Shot metadata, list of keypresses to reach the screen from current state)
# Navigation starts after bootstrap is dismissed (OK sent at the start of capture_all).
_HOME = []  # after 8× BACK, always at home carousel index 0 (Bluetooth)
_TO_NET = ["RIGHT", "RIGHT", "RIGHT", "RIGHT", "OK"]         # home→Network (idx 4)
_TO_WIFI = ["RIGHT", "RIGHT", "RIGHT", "RIGHT", "RIGHT", "OK"]  # home→WiFi (idx 5)
_TO_SYS = ["RIGHT", "RIGHT", "RIGHT", "RIGHT", "RIGHT", "RIGHT", "OK"]  # home→System (idx 6)
# Network shell tools: Shell Tools is at idx 3 (after 3 regular items)
_NET_SHELL = ["RIGHT", "RIGHT", "RIGHT", "OK"]               # Network→Shell Tools submenu
# Ping is idx 11 in Net shell list; open tool with OK, then DOWN×3+OK to hit RUN button
_TO_PING_PARAM = _TO_NET + _NET_SHELL + ["RIGHT"] * 11 + ["OK"]
_RUN_PING = _TO_PING_PARAM + ["DOWN", "DOWN", "DOWN", "OK"]  # navigate to RUN and execute
# Nmap is idx 9 in Net shell list; 5 params → DOWN×5+OK
_TO_NMAP_PARAM = _TO_NET + _NET_SHELL + ["RIGHT"] * 9 + ["OK"]
# WiFi Shell Tools is the last item (idx 19 = LEFT wraps)
_WIFI_SHELL = ["LEFT", "OK"]                                  # WiFi→Shell Tools (last item)
# Airodump is idx 2 in WiFi shell; 22 params → DOWN×22+OK to RUN
_TO_AIRODUMP_PARAM = _TO_WIFI + _WIFI_SHELL + ["RIGHT", "RIGHT", "OK"]
_RUN_AIRODUMP = _TO_AIRODUMP_PARAM + ["DOWN"] * 22 + ["OK"]
# DEAUTH is idx 2 in WiFi regular tools
_TO_DEAUTH = _TO_WIFI + ["RIGHT", "RIGHT", "OK"]
# Bluetooth: home idx 0 → OK (opens Bluetooth carousel, only Shell Tools) → OK (opens submenu) → OK (opens Bleah param)
_TO_BLEAH_PARAM = ["OK", "OK", "OK"]
# System carousel order: About(0) SysMonitor(1) WebServer(2) Settings(3)
_TO_SYSMON = _TO_SYS + ["RIGHT", "OK"]
_TO_SETTINGS = _TO_SYS + ["RIGHT", "RIGHT", "RIGHT", "OK"]
_TO_ABOUT = _TO_SYS + ["OK"]

SHOTS: list[tuple[Shot, list[str]]] = [
    # ── Home ──────────────────────────────────────────────────────────────────
    (
        Shot(
            slug="01_home_carousel",
            title="Home — Categories",
            description="Main navigation carousel showing all tool categories available on the device.",
            screen_type="CarouselScreen",
            category="Navigation",
            tags=["home", "carousel", "navigation", "categories"],
        ),
        _HOME,
    ),
    # ── WiFi category ─────────────────────────────────────────────────────────
    (
        Shot(
            slug="02_category_wifi",
            title="WiFi Tools",
            description="Carousel of offensive WiFi tools: deauth, beacon spam, evil portal, and more.",
            screen_type="CarouselScreen",
            category="WiFi",
            tags=["wifi", "carousel", "offensive", "tools"],
        ),
        _TO_WIFI,
    ),
    # ── Network category ──────────────────────────────────────────────────────
    (
        Shot(
            slug="03_category_net",
            title="Network Tools",
            description="Carousel of network reconnaissance tools: ping, nmap, traceroute, arp-scan, and more.",
            screen_type="CarouselScreen",
            category="Network",
            tags=["network", "carousel", "recon", "tools"],
        ),
        _TO_NET,
    ),
    # ── Shell Tools submenu ───────────────────────────────────────────────────
    (
        Shot(
            slug="04_shell_tools_submenu",
            title="Shell Tools — Network",
            description="Shell Tools submenu showing CLI-wrapped network utilities: nmap, ping, arp-scan, traceroute, etc.",
            screen_type="CarouselScreen",
            category="Network",
            tags=["shell-tools", "carousel", "network", "submenu"],
        ),
        _TO_NET + _NET_SHELL,
    ),
    # ── Param screens ─────────────────────────────────────────────────────────
    (
        Shot(
            slug="05_param_ping",
            title="Params — Ping",
            description="Parameter form for the ping tool. Fields: host, count, timeout. Supports keyboard entry.",
            screen_type="ParamScreen",
            category="Network",
            tags=["ping", "params", "network", "form"],
        ),
        _TO_PING_PARAM,
    ),
    (
        Shot(
            slug="06_param_nmap",
            title="Params — Nmap",
            description="Parameter form for nmap: target, scan type (ping/quick/service), timing T1-T5, port range.",
            screen_type="ParamScreen",
            category="Network",
            tags=["nmap", "params", "network", "form", "scanner"],
        ),
        _TO_NMAP_PARAM,
    ),
    (
        Shot(
            slug="07_param_airodump",
            title="Params — Airodump-ng",
            description="Parameter form for airodump-ng: interface, channel, BSSID filter, output format.",
            screen_type="ParamScreen",
            category="WiFi",
            tags=["airodump", "params", "wifi", "form", "capture"],
        ),
        _TO_AIRODUMP_PARAM,
    ),
    (
        Shot(
            slug="08_param_deauth",
            title="Legal Warning — Deauth",
            description="Legal warning screen shown before the Wi-Fi deauthentication attack tool.",
            screen_type="ParamScreen",
            category="WiFi",
            tags=["deauth", "warning", "wifi", "legal"],
        ),
        _TO_DEAUTH,
    ),
    (
        Shot(
            slug="09_param_bleah",
            title="Params — Bleah",
            description="Parameter form for Bleah BLE enumerator: target MAC, adapter index, read/write flags.",
            screen_type="ParamScreen",
            category="Bluetooth",
            tags=["ble", "bluetooth", "params", "form", "bleah"],
        ),
        _TO_BLEAH_PARAM,
    ),
    # ── Output screens ────────────────────────────────────────────────────────
    (
        Shot(
            slug="10_output_ping",
            title="Output — Ping Running",
            description="Live text output screen while ping is running against the mock host 8.8.8.8.",
            screen_type="OutputScreen",
            category="Network",
            tags=["ping", "output", "running", "network"],
        ),
        _RUN_PING,  # navigate to RUN button (DOWN×3) and execute
    ),
    (
        Shot(
            slug="11_rich_ping_stats",
            title="Rich Output — Ping Stats",
            description="Structured ping results: AVG latency, jitter, packet loss, and count cards with sparkline.",
            screen_type="RichOutputScreen",
            category="Network",
            tags=["ping", "stats", "rich-output", "sparkline", "network"],
        ),
        _RUN_PING,  # same path; settle window collects frames as ping runs
    ),
    (
        Shot(
            slug="12_rich_ping_chart",
            title="Rich Output — Ping Chart",
            description="Full line chart of ping RTT over time showing latency trend.",
            screen_type="RichOutputScreen",
            category="Network",
            tags=["ping", "chart", "rich-output", "line-chart", "network"],
        ),
        _RUN_PING + ["RIGHT"],  # after ping starts, RIGHT to chart page
    ),
    # ── WiFi Scan (mock HAL returns real simulated APs) ───────────────────────
    # Scan is idx 14 in WiFi regular tools; open with OK, wait for scan to complete
    (
        Shot(
            slug="13_wifi_scan",
            title="WiFi Scan",
            description="Wi-Fi network scan showing nearby access points with SSID, signal strength, and encryption.",
            screen_type="RichOutputScreen",
            category="WiFi",
            tags=["wifi-scan", "ap", "table", "wifi", "scan"],
        ),
        _TO_WIFI + ["RIGHT"] * 14 + ["OK"],
    ),
    # ── System ────────────────────────────────────────────────────────────────
    (
        Shot(
            slug="14_sysmon_dashboard",
            title="Sysmon — Dashboard",
            description="System monitor: CPU usage, RAM, temperature, uptime, and network I/O with sparklines.",
            screen_type="RichOutputScreen",
            category="System",
            tags=["sysmon", "system", "dashboard", "cpu", "memory"],
        ),
        _TO_SYSMON,
    ),
    (
        Shot(
            slug="15_settings",
            title="Settings",
            description="Settings screen: theme picker (dark-cyan, dark-green, light, flipper) and menu mode selector.",
            screen_type="ToolScreen",
            category="System",
            tags=["settings", "system", "theme", "configuration"],
        ),
        _TO_SETTINGS,
    ),
    (
        Shot(
            slug="16_about",
            title="About",
            description="About screen: flint logo, version number, license, target platform, and contributors.",
            screen_type="ToolScreen",
            category="System",
            tags=["about", "system", "version", "info"],
        ),
        _TO_ABOUT,
    ),
]


async def _wait_for_frame(ws, prev_data: bytes | None, timeout: float = 5.0) -> bytes:
    """Wait until a frame different from prev_data arrives."""
    deadline = asyncio.get_event_loop().time() + timeout
    async for msg in ws:
        if isinstance(msg, bytes) and msg != prev_data:
            return msg
        if asyncio.get_event_loop().time() > deadline:
            break
    return prev_data or b""


def _jpeg_to_png(jpeg_data: bytes) -> Image.Image:
    return Image.open(io.BytesIO(jpeg_data)).convert("RGB")


def _save(img: Image.Image, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(path), format="PNG")
    print(f"  saved {path.relative_to(REPO_ROOT)}")


def _save_metadata(shot: Shot, out_dir: Path) -> None:
    meta = {
        "slug": shot.slug,
        "title": shot.title,
        "description": shot.description,
        "screen_type": shot.screen_type,
        "category": shot.category,
        "tags": shot.tags,
        "files": {
            "1x": f"1x/{shot.slug}.png",
            "2x": f"2x/{shot.slug}.png",
        },
    }
    path = out_dir / f"{shot.slug}.json"
    path.write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    print(f"  saved {path.relative_to(REPO_ROOT)}")


async def start_app() -> asyncio.subprocess.Process:
    env = os.environ.copy()
    env.update({
        "FLINT_TARGET": "emulator",
        "FLINT_MOCK_HAL": "1",
        "FLINT_HEADLESS": "1",
        "FLINT_WEB": "1",
    })
    proc = await asyncio.create_subprocess_exec(
        str(VENV_PYTHON), "-m", "flint",
        cwd=str(REPO_ROOT),
        env=env,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    # Wait until the HTTP API responds — this means bootstrap is done and web server is up.
    # Use HTTP (not WS) so we don't consume the first screencast frame.
    import urllib.request
    print("Waiting for WebSocket to become available...")
    for attempt in range(80):
        await asyncio.sleep(0.25)
        try:
            loop = asyncio.get_event_loop()
            resp = await loop.run_in_executor(
                None,
                lambda: urllib.request.urlopen(
                    f"http://127.0.0.1:{PORT}/api/status", timeout=0.5
                ).read()
            )
            if resp:
                print(f"WebSocket ready after ~{attempt * 0.25:.1f}s")
                await asyncio.sleep(0.1)
                return proc
        except Exception:
            pass
    print("WARNING: web server did not become available in 20s, proceeding anyway")
    return proc


async def _recv(ws, timeout: float = 2.0) -> bytes:
    try:
        return await asyncio.wait_for(ws.recv(), timeout=timeout)
    except asyncio.TimeoutError:
        return b""


async def _navigate_and_capture(slug: str, keys: list[str]) -> bytes:
    """Open a 1x WS connection, navigate key-by-key, and return the final frame.

    Strategy: send each key then wait for the resulting frame (send→recv per key).
    This guarantees we see the state after each keypress. After all keys, poll
    for any additional frames during a settle window (needed for running tools).
    """
    OUTPUT_SLUGS = {"10_output_ping", "11_rich_ping_stats", "12_rich_ping_chart", "13_wifi_scan"}

    async with ws_connect(WS_URL_1X, ping_interval=None) as ws:
        # Consume the initial home carousel frame
        frame = await _recv(ws, timeout=5.0)
        if not frame:
            return b""

        if not keys:
            return frame

        # Send each key, wait for the resulting frame before sending the next
        for key in keys:
            await ws.send(key)
            f = await _recv(ws, timeout=1.0)
            if f:
                frame = f

        # Settle window for tool output screens
        if slug in OUTPUT_SLUGS:
            deadline = asyncio.get_event_loop().time() + 6.0
            while asyncio.get_event_loop().time() < deadline:
                f = await _recv(ws, timeout=0.5)
                if f:
                    frame = f

        return frame


async def _capture_shot(shot: Shot, keys: list[str]) -> None:
    """Navigate to a shot, capture 1x frame, upscale to 2x with PIL."""
    frame_1x = await _navigate_and_capture(shot.slug, keys)

    img_1x = _jpeg_to_png(frame_1x)
    # Upscale 2x with nearest-neighbour to preserve pixel-art sharpness
    w, h = img_1x.size
    img_2x = img_1x.resize((w * 2, h * 2), Image.Resampling.NEAREST)

    _save(img_1x, OUT_DIR / "1x" / f"{shot.slug}.png")
    _save(img_2x, OUT_DIR / "2x" / f"{shot.slug}.png")
    _save_metadata(shot, OUT_DIR)



async def _kill_port() -> None:
    """Kill any process on PORT and wait until the port is confirmed free."""
    for _ in range(3):
        lsof_proc = await asyncio.create_subprocess_exec(
            "bash", "-c", f"lsof -ti:{PORT} | xargs kill -9 2>/dev/null; true",
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )
        await lsof_proc.wait()
        await asyncio.sleep(0.3)

    # Wait until port is actually free (up to 3s)
    for _ in range(12):
        check = await asyncio.create_subprocess_exec(
            "bash", "-c", f"lsof -ti:{PORT} 2>/dev/null | grep -q . && echo busy || echo free",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )
        out, _ = await check.communicate()
        if out.strip() == b"free":
            return
        await asyncio.sleep(0.25)

    print(f"WARNING: port {PORT} may still be in use")


async def capture_all() -> None:
    for shot, keys in SHOTS:
        print(f"\n→ {shot.slug}")

        # Fresh app instance per shot — always starts at home carousel index 0
        await _kill_port()
        proc = await start_app()

        try:
            await _capture_shot(shot, keys)
        finally:
            proc.send_signal(signal.SIGTERM)
            try:
                await asyncio.wait_for(proc.wait(), timeout=3)
            except asyncio.TimeoutError:
                proc.kill()
                await asyncio.sleep(0.5)
            # Ensure the port is fully released before next iteration
            await _kill_port()


def _set_prefs(menu_mode: str = "carousel") -> dict:
    """Force prefs to carousel mode, return original data for restore."""
    prefs_path = Path.home() / ".flint" / "prefs.json"
    original: dict = {}
    try:
        if prefs_path.exists():
            original = json.loads(prefs_path.read_text())
        new_prefs = {**original, "menu_mode": menu_mode}
        prefs_path.parent.mkdir(parents=True, exist_ok=True)
        prefs_path.write_text(json.dumps(new_prefs, indent=2))
    except Exception as e:
        print(f"Warning: could not set prefs: {e}")
    return original


def _restore_prefs(original: dict) -> None:
    prefs_path = Path.home() / ".flint" / "prefs.json"
    try:
        if original:
            prefs_path.write_text(json.dumps(original, indent=2))
    except Exception as e:
        print(f"Warning: could not restore prefs: {e}")


async def main() -> None:
    await _kill_port()  # ensure clean state before starting
    original_prefs = _set_prefs("carousel")
    try:
        await capture_all()
        print("\nDone.")
    finally:
        await _kill_port()
        _restore_prefs(original_prefs)


if __name__ == "__main__":
    asyncio.run(main())
