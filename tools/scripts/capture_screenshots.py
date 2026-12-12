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
import json
import os
import secrets
import signal
import string
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from flint.core.registry import Registry
from flint.display.image_utils import jpeg_to_rgb, resize_nearest
from flint.shell.shell_tool import ShellTool
from pixie.keys import KEY2

try:
    from websockets.asyncio.client import connect as ws_connect
except ImportError:
    from websockets.client import connect as ws_connect  # type: ignore[attr-defined,no-redef]

REPO_ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = REPO_ROOT / "docs" / "screenshots"
VENV_PYTHON = REPO_ROOT / ".venv" / "bin" / "python"
PORT = 8080

_AUTH_TOKEN: str | None = None


def _random_password(length: int = 24) -> str:
    return "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(length))


def _ws_url(path: str, scale: int = 1) -> str:
    qs = f"scale={scale}"
    if _AUTH_TOKEN:
        qs += f"&token={_AUTH_TOKEN}"
    return f"ws://127.0.0.1:{PORT}{path}?{qs}"


# WS URLs are built dynamically via _ws_url() — do not define module-level constants.


@dataclass
class Shot:
    slug: str
    title: str
    description: str
    screen_type: str
    category: str
    tags: list[str] = field(default_factory=list)


# Each entry: (Shot metadata, list of keypresses to reach the screen from current state)
#
# Navigation is computed from the *live* Registry (flint/shell/shell.py's own
# category/tool ordering — categories() sorted A-Z with settings/system
# pinned last, tools within a category sorted by .name with any tool named
# "Settings" pinned last, ShellTool-wrapped tools pulled into a "Shell Tools"
# submenu slot) rather than hand-counted RIGHT-presses. The counted-index
# constants this replaced silently went stale every time a tool was added,
# removed, or renamed — nothing caught it because the drifted sequence still
# landed on *some* real screen, just not the one the slug/description named.
_PINNED_LAST = ("settings", "system")


def _sort_tools(tools: list) -> list:
    pinned = [t for t in tools if t.name.lower() in _PINNED_LAST]
    others = [t for t in tools if t.name.lower() not in _PINNED_LAST]
    return others + pinned


_REGISTRY: Registry | None = None


def _registry() -> Registry:
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = Registry()
        _REGISTRY.discover("tools")
    return _REGISTRY


def nav_to(category: str, tool_id: str | None = None) -> list[str]:
    """Keys from the Home screen to open *category*'s carousel, optionally
    continuing on to *tool_id* within it (regular or Shell-Tools-submenu)."""
    reg = _registry()
    categories = reg.categories()
    keys = _TO_HOME_MENU + ["RIGHT"] * categories.index(category) + ["OK"]
    if tool_id is None:
        return keys

    all_tools = [t for t in reg.all() if t.category == category and not getattr(t, "hidden", False)]
    shell_tools = [t for t in all_tools if isinstance(t, ShellTool)]
    regular = _sort_tools([t for t in all_tools if not isinstance(t, ShellTool)])

    regular_ids = [t.id for t in regular]
    if tool_id in regular_ids:
        return keys + ["RIGHT"] * regular_ids.index(tool_id) + ["OK"]

    shell_ids = [t.id for t in shell_tools]
    if tool_id in shell_ids:
        return keys + ["RIGHT"] * len(regular) + ["OK"] + ["RIGHT"] * shell_ids.index(tool_id) + ["OK"]

    raise ValueError(f"tool {tool_id!r} not found in category {category!r}")


_TO_HOME_MENU = ["OK"]  # Home screen → menu carousel

# Within WiFi carousel: Settings is pinned last. KEY2 opens Networks.
_TO_WIFI_SETTINGS = nav_to("WiFi", "wifi_manager") + [KEY2, "OK", "OK"]

# GPS: opens with live polling
_START_GPS_INFO = nav_to("GPS", "gps_info")

# ShellTool ParamScreen: 3 params then RUN (DOWN×3 + OK).
_TO_PING_PARAM = nav_to("Network", "ping")
_RUN_PING = _TO_PING_PARAM + ["DOWN"] * 3 + ["OK"]

_TO_SYSMON = nav_to("System", "sysmon")

_TO_WIFI_SCAN = nav_to("WiFi", "wifi_scan")

# Attack tools (WARN→CONFIG→STATUS flow) within WiFi:
# BEACON SPAM: open→WARN→OK→CONFIG(3 params)→DOWN×3→OK(RUN)
_TO_BEACON_STATUS = nav_to("WiFi", "beacon_spam") + ["OK"] + ["DOWN"] * 3 + ["OK"]
# DEAUTH: open→WARN→OK→CONFIG(4 params)→DOWN×4→OK(RUN)
_TO_DEAUTH_STATUS = nav_to("WiFi", "wifi_deauth") + ["OK"] + ["DOWN"] * 4 + ["OK"]
# Handshake Capture: open→WARN→OK→CONFIG(5 params)→DOWN×5→OK(RUN)
_TO_HANDSHAKE_STATUS = nav_to("WiFi", "handshake_capture") + ["OK"] + ["DOWN"] * 5 + ["OK"]
# PROBE SCAN: open then TAB to start capture
_TO_PROBE_SCAN = nav_to("WiFi", "probe_scan") + ["OK"]       # OK starts capture

_TO_TETRIS = nav_to("Games", "tetris")
# Device Finder / Station Scan: auto-start on open
_TO_DEVICE_FINDER = nav_to("WiFi", "device_finder")
_TO_STATION_SCAN = nav_to("WiFi", "station_scan")
# Anomaly Detector: monitoring starts as soon as it opens
_START_ANOMALY = nav_to("Network", "anomaly_detector")
# CCTV Scanner: OK to start scan
_START_CCTV = nav_to("Network", "cctv_scanner") + ["OK"]

# NFC Read listens as soon as its screen opens (one OK from NFC's Home)
_START_NFC_READ = nav_to("NFC", "nfc") + ["OK"]

# TAB to start on LoRa Radio / RF Scan
_START_LORA_RX = nav_to("LoRa", "lora_radio") + [KEY2]       # slot 2 (key 5) = Listen
_START_RF_SCAN = nav_to("RF", "rf_scan") + ["OK"]            # OK starts the scan


SHOTS: list[tuple[Shot, list[str]]] = [
    (
        Shot(
            slug="00_home",
            title="Home",
            description="Home screen with clock, mascot, and quick-access shortcuts.",
            screen_type="ToolScreen",
            category="Navigation",
            tags=["home", "clock", "mascot"],
        ),
        [],
    ),
    (
        Shot(
            slug="01_home_carousel",
            title="Home — Categories",
            description="Main navigation carousel showing all tool categories.",
            screen_type="CarouselScreen",
            category="Navigation",
            tags=["home", "carousel", "navigation"],
        ),
        _TO_HOME_MENU,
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
            slug="10_device_finder",
            title="Device Finder",
            description="Find a Wi-Fi device by proximity: a beep that speeds up as you get closer.",
            screen_type="RichOutputScreen",
            category="WiFi",
            tags=["device-finder", "rssi", "hunt", "wifi"],
        ),
        _TO_DEVICE_FINDER,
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
            slug="15_nfc_read",
            title="NFC Read",
            description="NFC tag scanner: passive scan results with tag type, UID, and SAK.",
            screen_type="ToolScreen",
            category="NFC",
            tags=["nfc", "scan", "rfid", "uid"],
        ),
        _START_NFC_READ,
    ),
    (
        Shot(
            slug="16_lora_radio",
            title="LoRa Radio — Receiving",
            description="LoRa radio receiver: frequency, SF, BW config and incoming packet log.",
            screen_type="ToolScreen",
            category="LoRa",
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
    (
        Shot(
            slug="18_gps_info",
            title="GPS Info",
            description="GPS fix dashboard: latitude, longitude, altitude, satellites, HDOP, speed.",
            screen_type="ToolScreen",
            category="GPS",
            tags=["gps", "location", "fix", "nmea"],
        ),
        _START_GPS_INFO,
    ),
    (
        Shot(
            slug="19_ble_spam_running",
            title="BLE Spam — Running",
            description="Bluetooth Low Energy spam attack active: mode, speed, packet counter.",
            screen_type="ToolScreen",
            category="Bluetooth",
            tags=["ble", "spam", "bluetooth", "attack"],
        ),
        nav_to("Bluetooth", "ble_spam") + ["OK", "OK"],  # dismiss warning → start
    ),
    (
        Shot(
            slug="20_codegotchi",
            title="CodeGotchi",
            description="Virtual pet companion: XP, tier, happiness, and tool usage stats.",
            screen_type="ToolScreen",
            category="Tools",
            tags=["codegotchi", "pet", "gamification"],
        ),
        nav_to("Tools", "codegotchi"),
    ),
    (
        Shot(
            slug="21_snake",
            title="Snake",
            description="Classic Snake game: score, growing snake, food on grid.",
            screen_type="ToolScreen",
            category="Games",
            tags=["snake", "game", "fun"],
        ),
        nav_to("Games", "snake"),
    ),
    (
        Shot(
            slug="22_evil_portal_config",
            title="Evil Portal — Config",
            description="Rogue AP configuration: SSID, template, interface, internet toggle.",
            screen_type="ParamScreen",
            category="WiFi",
            tags=["evil-portal", "config", "params", "wifi"],
        ),
        nav_to("WiFi", "evil_portal"),
    ),
    (
        Shot(
            slug="23_file_manager",
            title="File Manager",
            description="On-device file browser: navigate, rename, delete, edit files.",
            screen_type="FileBrowserScreen",
            category="System",
            tags=["file-manager", "files", "browser"],
        ),
        nav_to("System", "file_manager"),
    ),
    (
        Shot(
            slug="24_mac_tracker",
            title="MAC Tracker",
            description="MAC address tracking: seen devices, RSSI, frames, last seen timestamp.",
            screen_type="ToolScreen",
            category="WiFi",
            tags=["mac-tracker", "recon", "wifi", "monitor"],
        ),
        nav_to("WiFi", "mac_tracker"),  # auto-starts on open
    ),
    (
        Shot(
            slug="25_pwnagotchi",
            title="Pwnagotchi Detector",
            description="Detect nearby Pwnagotchi units: name, face, handshakes pwnd, RSSI.",
            screen_type="ToolScreen",
            category="WiFi",
            tags=["pwnagotchi", "detect", "wifi", "recon"],
        ),
        nav_to("WiFi", "pwnagotchi"),  # auto-starts on open
    ),
    (
        Shot(
            slug="26_virtual_keyboard",
            title="Virtual Keyboard",
            description="On-screen keyboard for password entry on keyboardless devices.",
            screen_type="VirtualKeyboardScreen",
            category="WiFi",
            tags=["keyboard", "text-entry", "password", "wifi"],
        ),
        _TO_WIFI_SETTINGS + ["RIGHT"],  # Settings status view → networks view
    ),
    (
        Shot(
            slug="27_tvbgone_pick",
            title="TV-B-Gone — Pick",
            description="TV-B-Gone region picker (step 1 of 3).",
            screen_type="ToolScreen",
            category="IR",
            tags=["tvbgone", "ir", "wizard"],
        ),
        nav_to("IR", "tvbgone"),
    ),
    (
        Shot(
            slug="28_tvbgone_blast",
            title="TV-B-Gone — Blasting",
            description="TV-B-Gone blasting power codes: live waveform, progress and code counter.",
            screen_type="ToolScreen",
            category="IR",
            tags=["tvbgone", "ir", "blast"],
        ),
        nav_to("IR", "tvbgone") + ["OK"],
    ),
    (
        Shot(
            slug="29_ir_remote_categories",
            title="IR Remote — Categories",
            description="IR Remote universal library: device categories.",
            screen_type="ToolScreen",
            category="IR",
            tags=["ir", "remote", "universal"],
        ),
        nav_to("IR", "ir_remote") + ["OK"],
    ),
    (
        Shot(
            slug="30_ir_remote_buttons",
            title="IR Remote — Buttons",
            description="IR Remote button pad with power, volume and channel keys.",
            screen_type="ToolScreen",
            category="IR",
            tags=["ir", "remote", "button-pad"],
        ),
        nav_to("IR", "ir_remote") + ["OK", "OK"],
    ),
    (
        Shot(
            slug="31_emv_read",
            title="EMV Read",
            description="Contactless card read: masked PAN, holder and expiry.",
            screen_type="ToolScreen",
            category="NFC",
            tags=["nfc", "emv", "card"],
        ),
        nav_to("NFC", "emv_read"),
    ),
    (
        Shot(
            slug="32_nfc_write",
            title="NFC Write",
            description="NFC Write: kind, URL field and the Build step of the write flow.",
            screen_type="ToolScreen",
            category="NFC",
            tags=["nfc", "ndef", "write"],
        ),
        nav_to("NFC", "nfc") + ["DOWN", "DOWN", "OK"],
    ),
    (
        Shot(
            slug="33_nfc_apdu",
            title="APDU Shell",
            description="APDU shell: 3-step wizard with ATS and reply log.",
            screen_type="ToolScreen",
            category="NFC",
            tags=["nfc", "apdu", "iso-dep"],
        ),
        nav_to("NFC", "nfc_apdu") + ["OK"],
    ),
    (
        Shot(
            slug="34_nfc_read_detail",
            title="NFC Read — Detail",
            description="NFC tag detail: UID, NDEF record, URI, type and ATQA.",
            screen_type="ToolScreen",
            category="NFC",
            tags=["nfc", "scan", "detail"],
        ),
        _START_NFC_READ + ["OK"],
    ),
    (
        Shot(
            slug="35_rf_spectrum",
            title="RF Spectrum",
            description="Sub-GHz spectrum analyzer with peak marker.",
            screen_type="ToolScreen",
            category="RF",
            tags=["rf", "spectrum", "subghz"],
        ),
        nav_to("RF", "rf_spectrum"),
    ),
    (
        Shot(
            slug="36_rf_bruteforce",
            title="RF Bruteforce",
            description="Sub-GHz bruteforce transmitting codes with progress and waveform.",
            screen_type="ToolScreen",
            category="RF",
            tags=["rf", "bruteforce", "subghz"],
        ),
        nav_to("RF", "rf_bruteforce") + ["OK"],
    ),
    (
        Shot(
            slug="37_rf_signal_gen",
            title="RF Signal Gen",
            description="Sub-GHz signal generator: key, frequency and waveform preview.",
            screen_type="ToolScreen",
            category="RF",
            tags=["rf", "signal-gen", "subghz"],
        ),
        nav_to("RF", "rf_signal_gen") + ["OK"],
    ),
    (
        Shot(
            slug="38_subghz_wardriving",
            title="Sub-GHz Wardriving",
            description="Sub-GHz wardriving log with protocol, key and GPS.",
            screen_type="ToolScreen",
            category="RF",
            tags=["rf", "wardriving", "gps"],
        ),
        nav_to("RF", "subghz_wardriving"),
    ),
    (
        Shot(
            slug="39_nrf24_mousejack",
            title="MouseJack",
            description="nRF24 MouseJack: discovered wireless mice/keyboards.",
            screen_type="ToolScreen",
            category="RF",
            tags=["rf", "nrf24", "mousejack"],
        ),
        nav_to("RF", "nrf24_mousejack"),
    ),
    (
        Shot(
            slug="40_subghz",
            title="Sub-GHz",
            description="Sub-GHz Read: listening on 433.92 MHz with a history of captured remotes.",
            screen_type="ToolScreen",
            category="RF",
            tags=["rf", "subghz", "read", "replay"],
        ),
        nav_to("RF", "subghz") + ["OK", "OK"],
    ),
]

# Phase-2 keys — sent after settle window, for slugs that need an action post-settle
_PHASE2_KEYS: dict[str, list[str]] = {
    "26_virtual_keyboard": ["OK"],  # OK on first WPA2 AP → pushes VirtualKeyboardScreen
}

SHOT_LIST_MENU = Shot(
    slug="00_home_list",
    title="Home — List View",
    description="Main navigation list view showing all tool categories for quick access.",
    screen_type="ListMenuScreen",
    category="Navigation",
    tags=["home", "list", "navigation"],
)


async def _wait_for_frame(ws, prev_data: bytes | None, timeout: float = 5.0) -> bytes:
    """Wait until a frame different from prev_data arrives."""
    deadline = asyncio.get_event_loop().time() + timeout
    async for msg in ws:
        if isinstance(msg, bytes) and msg != prev_data:
            return msg
        if asyncio.get_event_loop().time() > deadline:
            break
    return prev_data or b""


def _jpeg_to_png(jpeg_data: bytes):
    return jpeg_to_rgb(jpeg_data)


def _save(img, path: Path) -> None:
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


async def _setup_auth() -> None:
    """Create a random credential via /api/auth/setup and store the session token."""
    global _AUTH_TOKEN
    username = f"capture_{secrets.token_hex(4)}"
    password = _random_password()

    # Discover the file API port (public endpoint, no auth required)
    loop = asyncio.get_event_loop()
    resp = await loop.run_in_executor(
        None,
        lambda: urllib.request.urlopen(
            f"http://127.0.0.1:{PORT}/api/auth/port", timeout=2.0
        ).read(),
    )
    info = json.loads(resp)
    file_port = info["port"]

    # POST /api/auth/setup on the file API port
    body = json.dumps({"username": username, "password": password}).encode()
    req = urllib.request.Request(
        f"http://127.0.0.1:{file_port}/api/auth/setup",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    resp = await loop.run_in_executor(None, lambda: urllib.request.urlopen(req, timeout=5.0).read())
    result = json.loads(resp)
    _AUTH_TOKEN = result["token"]
    print(f"  auth setup complete (user={username}, token={_AUTH_TOKEN[:12]}...)")


async def start_app() -> asyncio.subprocess.Process:
    env = os.environ.copy()
    env.update(
        {
            "FLINT_TARGET": "emulator",
            "FLINT_MOCK_HAL": "1",
            "FLINT_HEADLESS": "1",
            "FLINT_WEB": "1",
        }
    )
    proc = await asyncio.create_subprocess_exec(
        str(VENV_PYTHON),
        "-m",
        "flint",
        cwd=str(REPO_ROOT),
        env=env,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    # Wait for web server (poll public /api/auth/port; /api/status requires auth)
    print("Waiting for WebSocket to become available...")
    for attempt in range(80):
        await asyncio.sleep(0.25)
        try:
            loop = asyncio.get_event_loop()
            resp = await loop.run_in_executor(
                None,
                lambda: urllib.request.urlopen(
                    f"http://127.0.0.1:{PORT}/api/auth/port", timeout=0.5
                ).read(),
            )
            if resp:
                print(f"WebSocket ready after ~{attempt * 0.25:.1f}s")
                await _setup_auth()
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


async def _navigate_and_capture(
    slug: str,
    keys: list[str],
    phase2_keys: list[str] | None = None,
) -> bytes:
    """Open a 1x WS connection, navigate key-by-key, and return the final frame.

    Strategy: send each key then wait for the resulting frame (send→recv per key).
    This guarantees we see the state after each keypress. After all keys, poll
    for any additional frames during a settle window (needed for running tools).

    Some screens (e.g. virtual keyboard) require a phase-2 key press after the
    settle window — pass them via phase2_keys.
    """
    url_1x = _ws_url("/ws/screen", 1)

    # Settle time (seconds) per slug — screens that need data to accumulate before capture.
    SETTLE_TIMES: dict[str, float] = {
        "02_wifi_scan": 6.0,
        "03_ping_stats": 6.0,
        "04_ping_chart": 6.0,
        "06_deauth_running": 6.0,
        "07_beacon_spam_running": 6.0,
        "08_handshake_capture": 6.0,
        "09_probe_scan": 6.0,
        "10_device_finder": 4.0,
        "11_station_scan": 5.0,
        "12_anomaly_detector": 6.0,
        "13_cctv_scanner": 10.0,
        "14_tetris": 2.0,
        "15_nfc_read": 5.0,
        "16_lora_radio": 4.0,
        "17_rf_scan": 6.0,
        "18_gps_info": 3.0,
        "19_ble_spam_running": 4.0,
        "20_codegotchi": 1.0,
        "21_snake": 2.0,
        "24_mac_tracker": 4.0,
        "25_pwnagotchi": 4.0,
        "28_tvbgone_blast": 3.0,
        "31_emv_read": 3.0,
        "35_rf_spectrum": 3.0,
        "36_rf_bruteforce": 3.0,
        "38_subghz_wardriving": 3.0,
        "40_subghz": 3.0,
        "26_virtual_keyboard": 1.2,  # wait for AP scan to complete
    }

    async with ws_connect(url_1x, ping_interval=None) as ws:
        # Consume the initial home screen frame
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

        # Phase-2 keys sent after settle (e.g. OK to open virtual keyboard)
        if phase2_keys:
            for key in phase2_keys:
                await ws.send(key)
                f = await _recv(ws, timeout=1.0)
                if f:
                    frame = f

        return frame


async def _capture_shot(shot: Shot, keys: list[str]) -> None:
    """Navigate to a shot, capture 1x frame, upscale to 2x with PIL."""
    phase2 = _PHASE2_KEYS.get(shot.slug)
    frame_1x = await _navigate_and_capture(shot.slug, keys, phase2_keys=phase2)

    img_1x = _jpeg_to_png(frame_1x)
    # Upscale 2x with nearest-neighbour to preserve pixel-art sharpness
    w, h = img_1x.size
    img_2x = resize_nearest(img_1x, (w * 2, h * 2))

    _save(img_1x, OUT_DIR / "1x" / f"{shot.slug}.png")
    _save(img_2x, OUT_DIR / "2x" / f"{shot.slug}.png")
    _save_metadata(shot, OUT_DIR)


async def _kill_port() -> None:
    """Kill any process on PORT and wait until the port is confirmed free."""
    for _ in range(3):
        lsof_proc = await asyncio.create_subprocess_exec(
            "bash",
            "-c",
            f"lsof -ti:{PORT} | xargs kill -9 2>/dev/null; true",
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await lsof_proc.wait()
        await asyncio.sleep(0.3)

    # Wait until port is actually free (up to 3s)
    for _ in range(12):
        check = await asyncio.create_subprocess_exec(
            "bash",
            "-c",
            f"lsof -ti:{PORT} 2>/dev/null | grep -q . && echo busy || echo free",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        out, _ = await check.communicate()
        if out.strip() == b"free":
            return
        await asyncio.sleep(0.25)

    print(f"WARNING: port {PORT} may still be in use")


async def capture_all() -> None:
    global _AUTH_TOKEN
    for shot, keys in SHOTS:
        print(f"\n→ {shot.slug}")

        # Fresh app instance per shot — always starts at the home screen.
        # Every key list already starts with _TO_HOME_MENU (via nav_to()), so
        # it must not be prepended again — a doubled OK opens the first
        # category (Bluetooth) and every later RIGHT lands in the wrong place.
        actual_keys = keys

        _AUTH_TOKEN = None
        await _kill_port()
        proc = await start_app()

        try:
            await _capture_shot(shot, actual_keys)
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


async def capture_list_menu() -> None:
    """Capture the home list view (start app with list mode pref)."""
    print(f"\n→ {SHOT_LIST_MENU.slug}")
    original = _set_prefs("list")
    try:
        await _kill_port()
        proc = await start_app()
        try:
            frame_1x = await _navigate_and_capture(SHOT_LIST_MENU.slug, _TO_HOME_MENU)
            img_1x = _jpeg_to_png(frame_1x)
            w, h = img_1x.size
            img_2x = resize_nearest(img_1x, (w * 2, h * 2))
            _save(img_1x, OUT_DIR / "1x" / f"{SHOT_LIST_MENU.slug}.png")
            _save(img_2x, OUT_DIR / "2x" / f"{SHOT_LIST_MENU.slug}.png")
            _save_metadata(SHOT_LIST_MENU, OUT_DIR)
        finally:
            proc.send_signal(signal.SIGTERM)
            try:
                await asyncio.wait_for(proc.wait(), timeout=3)
            except asyncio.TimeoutError:
                proc.kill()
                await asyncio.sleep(0.5)
            await _kill_port()
    finally:
        _restore_prefs(original)


async def main() -> None:
    await _kill_port()  # ensure clean state before starting
    original_prefs = _set_prefs("carousel")
    try:
        await capture_all()
        await capture_list_menu()
        print("\nDone.")
    finally:
        await _kill_port()
        _restore_prefs(original_prefs)


if __name__ == "__main__":
    asyncio.run(main())
