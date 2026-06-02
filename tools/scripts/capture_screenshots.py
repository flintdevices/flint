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
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

try:
    from websockets.asyncio.client import connect as ws_connect
except ImportError:
    from websockets.client import connect as ws_connect  # type: ignore[attr-defined,no-redef]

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
_TO_WIFI = ["RIGHT"] * 5 + ["OK"]          # home (BT=0) → WiFi (idx 5)
_TO_NET  = ["RIGHT"] * 4 + ["OK"]          # home → Network (idx 4)
_TO_SYS  = ["RIGHT"] * 6 + ["OK"]          # home → System (idx 6, pinned last)

# Network carousel: regular tools sorted A-Z, then Shell Tools slot.
# Regular: Anomaly Detector(0), CCTV Scanner(1), DNS Spoof(2), Shell Tools(3)
# Ping is in Shell Tools at idx 11. ShellTool ParamScreen: 3 params then RUN.
_TO_PING_PARAM = _TO_NET + ["RIGHT"] * 3 + ["OK"] + ["RIGHT"] * 11 + ["OK"]
_RUN_PING      = _TO_PING_PARAM + ["DOWN"] * 3 + ["OK"]

# Sys Monitor is at System idx 1 (About(0), Sys Monitor(1), Web Server(2), Settings(3))
_TO_SYSMON    = _TO_SYS + ["RIGHT"] * 1 + ["OK"]
# WiFi carousel: regular tools sorted A-Z (idx 0-18), Shell Tools slot at idx 19.
# Scan is at WiFi regular idx 14
_TO_WIFI_SCAN = _TO_WIFI + ["RIGHT"] * 14 + ["OK"]

# Attack tools (all have WARN→CONFIG→STATUS flow)
# BEACON SPAM idx=1: OK(open)→WARN→OK(accept)→CONFIG(3 params)→DOWN×3→OK(RUN)
_TO_BEACON_STATUS    = _TO_WIFI + ["RIGHT"] * 1 + ["OK"] + ["OK"] + ["DOWN"] * 3 + ["OK"]
# DEAUTH idx=2: OK→WARN→OK→CONFIG(4 params)→DOWN×4→OK(RUN)
_TO_DEAUTH_STATUS    = _TO_WIFI + ["RIGHT"] * 2 + ["OK"] + ["OK"] + ["DOWN"] * 4 + ["OK"]
# Handshake Capture idx=7: OK→WARN→OK→CONFIG(5 params)→DOWN×5→OK(RUN)
_TO_HANDSHAKE_STATUS = _TO_WIFI + ["RIGHT"] * 7 + ["OK"] + ["OK"] + ["DOWN"] * 5 + ["OK"]
# PROBE SCAN idx=12: open then TAB to start capture
_TO_PROBE_SCAN = _TO_WIFI + ["RIGHT"] * 12 + ["OK"] + ["TAB"]

# New shots
# Games category is home idx 1; Tetris is Games idx 2
_TO_TETRIS = ["RIGHT"] * 1 + ["OK"] + ["RIGHT"] * 2 + ["OK"]
# Signal Monitor is WiFi regular idx 16; auto-starts on open
_TO_SIGMON = _TO_WIFI + ["RIGHT"] * 16 + ["OK"]
# Station Scan is WiFi regular idx 17; auto-starts on open
_TO_STATION_SCAN = _TO_WIFI + ["RIGHT"] * 17 + ["OK"]
# Anomaly Detector is Network idx 0; OK to start monitoring
_START_ANOMALY = _TO_NET + ["OK"]
# CCTV Scanner is Network idx 1; OK to start scan
_START_CCTV = _TO_NET + ["RIGHT"] * 1 + ["OK"] + ["OK"]

# NFC: home idx 4; NFC Scan is the only tool (idx 0); TAB to start scan
_TO_NFC       = ["RIGHT"] * 4 + ["OK"]
_START_NFC_SCAN = _TO_NFC + ["OK"] + ["TAB"]

# RF: home idx 6; LoRa Radio idx 0, RF Scan idx 1; TAB to start on each
_TO_RF          = ["RIGHT"] * 6 + ["OK"]
_START_LORA_RX  = _TO_RF + ["OK"] + ["TAB"]
_START_RF_SCAN  = _TO_RF + ["RIGHT"] * 1 + ["OK"] + ["TAB"]


SHOTS: list[tuple[Shot, list[str]]] = [
    (
        Shot(
            slug="01_home_carousel",
            title="Home — Categories",
            description="Main navigation carousel showing all tool categories.",
            screen_type="CarouselScreen",
            category="Navigation",
            tags=["home", "carousel", "navigation"],
        ),
        [],
    ),
    (
        Shot(
            slug="02_wifi_scan",
            title="WiFi Scan",
            description="Wi-Fi network scan: SSIDs, signal strength, encryption.",
            screen_type="RichOutputScreen",
            category="WiFi",
            tags=["wifi-scan", "ap", "table"],
        ),
        _TO_WIFI_SCAN,
    ),
    (
        Shot(
            slug="03_ping_stats",
            title="Rich Output — Ping Stats",
            description="Structured ping results: AVG latency, jitter, packet loss, sparkline.",
            screen_type="RichOutputScreen",
            category="Network",
            tags=["ping", "stats", "rich-output"],
        ),
        _RUN_PING,
    ),
    (
        Shot(
            slug="04_ping_chart",
            title="Rich Output — Ping Chart",
            description="Full line chart of ping RTT over time.",
            screen_type="RichOutputScreen",
            category="Network",
            tags=["ping", "chart", "line-chart"],
        ),
        _RUN_PING + ["RIGHT"],
    ),
    (
        Shot(
            slug="05_sysmon_dashboard",
            title="Sysmon — Dashboard",
            description="System monitor: CPU, RAM, temperature, uptime, network I/O.",
            screen_type="RichOutputScreen",
            category="System",
            tags=["sysmon", "dashboard", "cpu", "memory"],
        ),
        _TO_SYSMON,
    ),
    (
        Shot(
            slug="06_deauth_running",
            title="Deauth — Running",
            description="Wi-Fi deauth attack in progress: target AP, packet counter live.",
            screen_type="ToolScreen",
            category="WiFi",
            tags=["deauth", "attack", "running", "wifi"],
        ),
        _TO_DEAUTH_STATUS,
    ),
    (
        Shot(
            slug="07_beacon_spam_running",
            title="Beacon Spam — Running",
            description="Beacon spam active: mode, channel, round counter live.",
            screen_type="ToolScreen",
            category="WiFi",
            tags=["beacon-spam", "attack", "running", "wifi"],
        ),
        _TO_BEACON_STATUS,
    ),
    (
        Shot(
            slug="08_handshake_capture",
            title="Handshake Capture — Running",
            description="WPA handshake capture in progress: EAPOL count, .cap file.",
            screen_type="ToolScreen",
            category="WiFi",
            tags=["handshake", "capture", "eapol", "wifi"],
        ),
        _TO_HANDSHAKE_STATUS,
    ),
    (
        Shot(
            slug="09_probe_scan",
            title="Probe Scan",
            description="Passive probe scan: nearby device MACs and their requested SSIDs.",
            screen_type="ToolScreen",
            category="WiFi",
            tags=["probe-scan", "recon", "wifi"],
        ),
        _TO_PROBE_SCAN,
    ),
    (
        Shot(
            slug="10_signal_monitor",
            title="Signal Monitor",
            description="Real-time RSSI line chart: signal strength over time for nearby APs.",
            screen_type="RichOutputScreen",
            category="WiFi",
            tags=["sigmon", "rssi", "line-chart", "wifi"],
        ),
        _TO_SIGMON,
    ),
    (
        Shot(
            slug="11_station_scan",
            title="Station Scan",
            description="Connected client discovery: MAC addresses, vendor, signal, packet count.",
            screen_type="RichOutputScreen",
            category="WiFi",
            tags=["station-scan", "clients", "recon", "wifi"],
        ),
        _TO_STATION_SCAN,
    ),
    (
        Shot(
            slug="12_anomaly_detector",
            title="Anomaly Detector — Monitoring",
            description="Network anomaly detection: live packet rate, anomaly score, alerts.",
            screen_type="ToolScreen",
            category="Network",
            tags=["anomaly", "ids", "network", "defensive"],
        ),
        _START_ANOMALY,
    ),
    (
        Shot(
            slug="13_cctv_scanner",
            title="CCTV Scanner",
            description="IoT camera discovery: scan results with IP, brand, open ports, streams.",
            screen_type="ToolScreen",
            category="Network",
            tags=["cctv", "iot", "scanner", "network"],
        ),
        _START_CCTV,
    ),
    (
        Shot(
            slug="14_tetris",
            title="Tetris",
            description="Tetris running on the device: falling blocks, score, level, lines.",
            screen_type="ToolScreen",
            category="Games",
            tags=["tetris", "game", "fun"],
        ),
        _TO_TETRIS,
    ),
    (
        Shot(
            slug="15_nfc_scan",
            title="NFC Scan",
            description="NFC tag scanner: passive scan results with tag type, UID, and SAK.",
            screen_type="ToolScreen",
            category="NFC",
            tags=["nfc", "scan", "rfid", "uid"],
        ),
        _START_NFC_SCAN,
    ),
    (
        Shot(
            slug="16_lora_radio",
            title="LoRa Radio — Receiving",
            description="LoRa radio receiver: frequency, SF, BW config and incoming packet log.",
            screen_type="ToolScreen",
            category="RF",
            tags=["lora", "rf", "receive", "packet"],
        ),
        _START_LORA_RX,
    ),
    (
        Shot(
            slug="17_rf_scan",
            title="RF Scan & Copy",
            description="Sub-GHz signal scanner: frequency, protocol, key, and bit length.",
            screen_type="ToolScreen",
            category="RF",
            tags=["rf", "subghz", "scan", "cc1101"],
        ),
        _START_RF_SCAN,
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
    # Settle time (seconds) per slug — screens that need data to accumulate before capture.
    SETTLE_TIMES: dict[str, float] = {
        "02_wifi_scan":         6.0,
        "03_ping_stats":        6.0,
        "04_ping_chart":        6.0,
        "06_deauth_running":    6.0,
        "07_beacon_spam_running": 6.0,
        "08_handshake_capture": 6.0,
        "09_probe_scan":        6.0,
        "10_signal_monitor":    4.0,
        "11_station_scan":      5.0,
        "12_anomaly_detector":  6.0,
        "13_cctv_scanner":      10.0,
        "14_tetris":            2.0,
        "15_nfc_scan":          5.0,
        "16_lora_radio":        4.0,
        "17_rf_scan":           6.0,
    }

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

        # Settle window for screens that need time to accumulate data
        settle = SETTLE_TIMES.get(slug, 0.0)
        if settle > 0:
            deadline = asyncio.get_event_loop().time() + settle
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
