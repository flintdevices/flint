# Device Finder Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a "Device Finder" Wi-Fi tool that lets a user pick a network (including hidden ones) or one of its connected clients from a passive monitor-mode scan, then home in on it with a proximity beep (and a visual meter) that speeds up as RSSI improves — while retiring `sigmon.py`, whose job this supersedes.

**Architecture:** One new `@flint_tool` (`tools/wifi/device_finder.py`) using `NavigationMixin` with three internal views (`networks` → `clients` → `hunt`), backed by a single long-lived `airodump-ng` monitor-mode capture (same mechanism as `station_scan.py`, extracted into a shared `tools/wifi/_airodump.py` module). A per-hunt worker thread looks up the target's current RSSI, maps it to a beep interval/pitch via a pure `rssi_to_beep()` function, and calls `ctx.hal.sound_beep()`.

**Tech Stack:** Python 3, PIL/Pillow (pixie), `airodump-ng` (existing HAL/monitor-mode plumbing), pytest with `FLINT_MOCK_HAL=1`.

**Design spec:** `docs/superpowers/specs/2026-12-11-device-finder-design.md` — read it for the full rationale (passive vs. active scanning, why `sigmon.py` is retired, RSSI→beep table). This plan is the concrete execution of that spec, with one simplification noted in Task 6 (a single `airodump-ng` session at `--write-interval 1` for the tool's whole lifetime, instead of restarting the capture when entering Hunt — same end behavior, far less moving state).

---

## File Structure

| File | Status | Responsibility |
|---|---|---|
| `tools/wifi/_airodump.py` | new | `parse_airodump_csv()` + `oui_lookup()`, extracted from `station_scan.py` (pure, no I/O side effects beyond reading the given path) |
| `tools/wifi/station_scan.py` | modified | imports from `_airodump.py` instead of defining the parser itself; no behavior change |
| `tools/wifi/wifi_scan.py` | modified | one-line fix: blank SSID renders as `<hidden>` |
| `tools/wifi/device_finder.py` | new | the tool: `networks` / `clients` / `hunt` views, `rssi_to_beep()` |
| `tools/wifi/sigmon.py` | deleted | superseded by `device_finder.py`'s hunt view |
| `tests/test_airodump.py` | new | parser unit tests |
| `tests/test_wifi_scan.py` | modified | one new case for the `<hidden>` fix |
| `tests/test_device_finder.py` | new | contract + view-transition + render tests |
| `tests/test_sigmon.py` | deleted | tool is gone |
| `README.md`, `docs/roadmap-features.md`, `tools/scripts/capture_screenshots.py` | modified | drop `sigmon` references, add `device_finder` |

---

### Task 1: Extract `tools/wifi/_airodump.py` and add AP power

**Files:**
- Create: `tools/wifi/_airodump.py`
- Modify: `tools/wifi/station_scan.py:1-132` (imports + delete the moved code)
- Test: `tests/test_airodump.py`

This is a pure refactor of `station_scan.py` plus one addition: the AP section of the parser currently captures `essid`/`channel`/`encryption` but not `power` (field index 8 in airodump's AP CSV rows) — Device Finder's "hunt the network directly" mode needs it, and it costs nothing to add here.

- [ ] **Step 1: Write the failing test for the extracted module**

Create `tests/test_airodump.py`:

```python
import os
os.environ["FLINT_MOCK_HAL"] = "1"

from tools.wifi._airodump import oui_lookup, parse_airodump_csv

_AP_SECTION = (
    "BSSID, First time seen, Last time seen, channel, Speed, Privacy, "
    "Cipher, Authentication, Power, # beacons, # IV, LAN IP, ID-length, ESSID, Key\n"
    "AA:BB:CC:DD:EE:01, 2026-01-01 00:00:00, 2026-01-01 00:01:00, 6, 54, "
    "WPA2, CCMP, PSK, -45, 120, 0, 0.0.0.0, 8, FlintLab, \n"
    "AA:BB:CC:DD:EE:02, 2026-01-01 00:00:00, 2026-01-01 00:01:00, 11, 54, "
    "WEP, WEP, SKA, -80, 40, 0, 0.0.0.0, 0, , \n"
)

_CLIENT_SECTION = (
    "Station MAC, First time seen, Last time seen, Power, # packets, BSSID, Probed ESSIDs\n"
    "11:22:33:44:55:66, 2026-01-01 00:00:00, 2026-01-01 00:01:00, -55, 42, "
    "AA:BB:CC:DD:EE:01, SomeProbe\n"
)

_CSV = _AP_SECTION + "\n" + _CLIENT_SECTION


def test_parse_ap_section_captures_power_and_essid(tmp_path):
    path = tmp_path / "capture-01.csv"
    path.write_text(_CSV)

    clients, aps = parse_airodump_csv(str(path))

    ap = aps["AA:BB:CC:DD:EE:01"]
    assert ap["essid"] == "FlintLab"
    assert ap["channel"] == 6
    assert ap["encryption"] == "WPA2"
    assert ap["power"] == -45


def test_parse_ap_section_blank_essid_is_hidden(tmp_path):
    path = tmp_path / "capture-02.csv"
    path.write_text(_CSV)

    _, aps = parse_airodump_csv(str(path))

    assert aps["AA:BB:CC:DD:EE:02"]["essid"] == "<hidden>"
    assert aps["AA:BB:CC:DD:EE:02"]["power"] == -80


def test_parse_client_section(tmp_path):
    path = tmp_path / "capture-03.csv"
    path.write_text(_CSV)

    clients, _ = parse_airodump_csv(str(path))

    assert len(clients) == 1
    cl = clients[0]
    assert cl["mac"] == "11:22:33:44:55:66"
    assert cl["bssid"] == "AA:BB:CC:DD:EE:01"
    assert cl["power"] == -55
    assert cl["packets"] == 42
    assert cl["probes"] == ["SomeProbe"]
    assert cl["essid"] == "FlintLab"


def test_parse_missing_file_returns_empty(tmp_path):
    clients, aps = parse_airodump_csv(str(tmp_path / "nope.csv"))
    assert clients == []
    assert aps == {}


def test_oui_lookup_known_and_unknown():
    assert oui_lookup("FC:F5:C4:00:00:00") == "Apple"
    assert oui_lookup("00:00:00:00:00:00") == ""
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_airodump.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'tools.wifi._airodump'`

- [ ] **Step 3: Create `tools/wifi/_airodump.py`**

```python
"""Shared airodump-ng CSV parsing, used by station_scan.py and device_finder.py.

Both tools run `airodump-ng --output-format csv` in monitor mode and read the
resulting CSV, which has two blank-line-separated sections: discovered APs
(from beacon frames) and discovered client stations (from data frames,
matched to their AP by BSSID). This is a passive capture — no probe requests
are sent, so hidden networks (empty ESSID in their beacons) are seen too,
just without a name.

Extracted 2026-12-11 from tools/wifi/station_scan.py so tools/wifi/device_finder.py
can reuse it without duplicating ~70 lines of parsing — see
docs/superpowers/specs/2026-12-11-device-finder-design.md.
"""
from __future__ import annotations
import re

OUI_TABLE: dict[str, str] = {
    "00:50:F2": "Microsoft",
    "00:0C:29": "VMware",
    "00:15:5D": "Hyper-V",
    "3C:5A:B4": "Google",
    "DC:A6:32": "RPi",
    "B8:27:EB": "RPi",
    "E4:5F:01": "RPi",
    "28:6C:07": "Xiaomi",
    "F8:A2:D6": "Samsung",
    "FC:F5:C4": "Apple",
    "F0:D4:F6": "Apple",
    "AC:BC:32": "Apple",
    "88:E9:FE": "Apple",
    "3C:22:FB": "Apple",
    "30:B4:9E": "TP-Link",
    "50:C7:BF": "TP-Link",
    "98:DA:C4": "TP-Link",
    "00:1E:58": "D-Link",
    "20:AA:4B": "Cisco",
    "00:1B:2F": "Netgear",
    "E0:46:9A": "Netgear",
    "00:24:D7": "Intel",
    "F8:34:41": "Intel",
    "7C:B0:C2": "Intel",
}

_MAC_RE = re.compile(r"^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$")


def oui_lookup(mac: str) -> str:
    return OUI_TABLE.get(mac[:8].upper(), "")


def parse_airodump_csv(path: str) -> tuple[list[dict], dict[str, dict]]:
    """Parse an airodump-ng CSV file into (clients, aps) without importing pandas.

    aps: {bssid: {"essid", "channel", "encryption", "power"}} — "essid" is
    "<hidden>" when the AP broadcasts no name.
    clients: [{"mac", "bssid", "power", "packets", "probes", "vendor", "essid"}]
    """
    clients: list[dict] = []
    aps: dict[str, dict] = {}

    try:
        with open(path, errors="ignore") as fh:
            raw = fh.read()
    except OSError:
        return clients, aps

    sections = raw.split("\r\n\r\n")
    if len(sections) < 2:
        sections = raw.split("\n\n")

    if sections:
        for line in sections[0].strip().splitlines()[1:]:
            fields = [f.strip() for f in line.split(",")]
            if len(fields) < 14:
                continue
            bssid = fields[0]
            if not _MAC_RE.match(bssid):
                continue
            try:
                ch = int(fields[3]) if fields[3].lstrip("-").isdigit() else 0
            except (ValueError, IndexError):
                ch = 0
            try:
                power = int(fields[8]) if fields[8].lstrip("-").isdigit() else -100
            except (ValueError, IndexError):
                power = -100
            enc = fields[5] if len(fields) > 5 else ""
            essid = fields[13] if len(fields) > 13 else ""
            aps[bssid] = {
                "essid": essid or "<hidden>",
                "channel": ch,
                "encryption": enc,
                "power": power,
            }

    if len(sections) >= 2:
        for line in sections[1].strip().splitlines()[1:]:
            fields = [f.strip() for f in line.split(",")]
            if len(fields) < 6:
                continue
            mac = fields[0]
            if not _MAC_RE.match(mac):
                continue
            try:
                power = int(fields[3]) if fields[3].lstrip("-").isdigit() else -100
            except (ValueError, IndexError):
                power = -100
            try:
                packets = int(fields[4]) if fields[4].isdigit() else 0
            except (ValueError, IndexError):
                packets = 0
            assoc = fields[5] if len(fields) > 5 else ""
            probes_raw = fields[6] if len(fields) > 6 else ""
            probes = [p.strip() for p in probes_raw.split(",") if p.strip()]
            clients.append({
                "mac": mac,
                "bssid": assoc,
                "power": power,
                "packets": packets,
                "probes": probes,
                "vendor": oui_lookup(mac),
                "essid": aps.get(assoc, {}).get("essid", ""),
            })

    return clients, aps
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_airodump.py -v`
Expected: PASS (6 tests)

- [ ] **Step 5: Point `station_scan.py` at the shared module**

Modify `tools/wifi/station_scan.py`. Replace the import block and delete the
now-duplicated code (the `_OUI_TABLE` dict, `_oui_lookup`, and
`_parse_airodump_csv`, lines 8-132 of the original file):

```python
from flint.core.nav_mixin import NavigationMixin
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import ERROR, WARNING
from flint.ui.key_hints import render_action_bar, ACTION_BAR_H, HINT_H, render_key_hints
from pixie.keys import KEY1, KEY2
from flint.ui.primitives import draw_tool_header, HEADER_H
from pixie.screens.param_screen import ParamDef
from flint.ui.theme import Theme
from flint.ui.monitor_unavailable import MonitorGate
from pixie.widgets import ScrollableTable
from tools.wifi._airodump import parse_airodump_csv
from tools.wifi._iface import resolve_monitor_iface

if TYPE_CHECKING:
    from flint.core.context import FlintContext

_HEADER_H = HEADER_H  # ADR-0020: tracks the draw_tool_header strip height
_PAD_X = 4
_PAD_Y = 2
_CONTENT_TOP = _HEADER_H + _PAD_Y
# ADR-0023: the list view draws the (taller) positional action bar; the
# detail view draws the text-hint footer. Each reserves its own footer's
# actual height, not a shared constant.
_CONTENT_BOTTOM_OFFSET = HINT_H + _PAD_Y
_ACTION_BAR_BOTTOM_OFFSET = ACTION_BAR_H + 1

_SORT_MODES = ["packets", "probes"]
```

(This removes the `_OUI_TABLE` dict, `_oui_lookup`, and `_parse_airodump_csv`
entirely from this file — they now live only in `_airodump.py`.)

Then update the two call sites later in the same file:

```python
            if csv_files:
                clients, aps = parse_airodump_csv(csv_files[-1])
```

(was `_parse_airodump_csv(csv_files[-1])` — same line, new name, no other
change needed; `_oui_lookup` was only called from inside the old
`_parse_airodump_csv`, which is gone, so there is no other call site to fix).

- [ ] **Step 6: Run the full existing station_scan test suite to confirm no behavior changed**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_station_scan.py -v`
Expected: PASS (all tests, unchanged from before this refactor)

- [ ] **Step 7: Lint**

Run: `make lint`
Expected: clean (no new import-linter or ruff violations)

- [ ] **Step 8: Commit**

```bash
git add tools/wifi/_airodump.py tools/wifi/station_scan.py tests/test_airodump.py
git commit -m "$(cat <<'EOF'
refactor(wifi): extract airodump CSV parser to a shared module

station_scan.py and the upcoming device_finder.py both need it; this
also adds the AP-section power field the parser was dropping, needed
to track an access point's own RSSI directly (not just its clients').

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
EOF
)"
```

---

### Task 2: Fix hidden-SSID rendering in `wifi_scan.py`

**Files:**
- Modify: `tools/wifi/wifi_scan.py:80-86`
- Test: `tests/test_wifi_scan.py`

`WifiScan.render()` does `ap.get("ssid", "?")`, which only falls back when the
key is *missing* — a real hidden AP reports `ssid: ""`, which stays blank.

- [ ] **Step 1: Write the failing test**

Add to `tests/test_wifi_scan.py`:

```python
def test_ssid_label_blank_shows_hidden():
    from tools.wifi.wifi_scan import _ssid_label
    assert _ssid_label("") == "<hidden>"
    assert _ssid_label(None) == "<hidden>"
    assert _ssid_label("FlintLab") == "FlintLab"
```

- [ ] **Step 2: Run it to verify it fails**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_wifi_scan.py::test_ssid_label_blank_shows_hidden -v`
Expected: FAIL with `ImportError: cannot import name '_ssid_label'`

- [ ] **Step 3: Implement the fix**

In `tools/wifi/wifi_scan.py`, add this function above the `WifiScan` class
(after the imports):

```python
def _ssid_label(ssid: "str | None") -> str:
    return ssid if ssid else "<hidden>"
```

Then change the render loop (currently `ssid = ap.get("ssid", "?")[:16]`):

```python
        for i, ap in enumerate(self._aps[:7]):
            ssid = _ssid_label(ap.get("ssid"))[:16]
            rssi = ap.get("rssi", 0)
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_wifi_scan.py -v`
Expected: PASS (all tests, including the new one)

- [ ] **Step 5: Commit**

```bash
git add tools/wifi/wifi_scan.py tests/test_wifi_scan.py
git commit -m "$(cat <<'EOF'
fix(wifi): render hidden APs as <hidden> instead of blank

ap.get("ssid", "?") only falls back when the key is missing; a real
hidden AP reports ssid: "", which rendered as an empty line.

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
EOF
)"
```

---

### Task 3: `device_finder.py` skeleton + Networks view

**Files:**
- Create: `tools/wifi/device_finder.py`
- Test: `tests/test_device_finder.py`

Establishes the tool, its registry contract, the monitor-mode capture
worker (mirrors `station_scan.py`'s, but uses the current
`MonitorSourceGate` + `enter_monitor_mode`/`exit_monitor_mode` pattern —
`mac_tracker.py` / `multissid_tracker.py` use this; `station_scan.py`'s
`MonitorGate` + direct `wifi_monitor_mode()` call is the older pattern and
is not what new code should copy), and the first (root) view: the network
list.

- [ ] **Step 1: Write the failing contract tests**

Create `tests/test_device_finder.py`:

```python
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import pytest
from PIL import Image
from flint.display.config import ScaledDraw
from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.hal.factory import get_hal


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    from tools.wifi.device_finder import DeviceFinder
    return DeviceFinder()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("device_finder")
    assert t is not None
    assert t.name
    assert t.category


def test_init_returns_under_16ms(tool, ctx):
    start = time.perf_counter()
    tool.init(ctx)
    elapsed = time.perf_counter() - start
    tool.deinit(ctx)
    assert elapsed < 0.016, f"init took {elapsed*1000:.1f}ms, must be < 16ms"


def test_deinit_idempotent(tool, ctx):
    tool.init(ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)


def test_render_networks_view_does_not_raise(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_on_key_up_down_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "UP")
    tool.on_key(ctx, "DOWN")
    tool.deinit(ctx)


def test_on_key_back_from_root_exits(tool, ctx):
    tool.init(ctx)
    assert tool.on_key(ctx, "BACK") == "BACK"
    tool.deinit(ctx)


def test_on_key_ok_pushes_clients_view(tool, ctx):
    tool.init(ctx)
    tool._aps = {"AA:BB:CC:DD:EE:01": {"essid": "FlintLab", "channel": 6, "encryption": "WPA2", "power": -45}}
    tool.on_key(ctx, "OK")
    assert tool.current_view == "clients"
    tool.deinit(ctx)


def test_cli_params_declared(tool):
    assert tool.cli_params == []
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_device_finder.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'tools.wifi.device_finder'`

- [ ] **Step 3: Create `tools/wifi/device_finder.py`**

```python
from __future__ import annotations

import glob
import threading
import time
from collections import deque
from typing import TYPE_CHECKING, Any, Callable

from flint.core.nav_mixin import NavigationMixin
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import ERROR, SUCCESS, WARNING
from flint.ui.key_hints import ACTION_BAR_H, render_action_bar, render_key_hints
from flint.ui.monitor_source_gate import MonitorSourceGate
from flint.ui.primitives import HEADER_H, draw_tool_header
from flint.ui.theme import Theme
from pixie.keys import KEY1, KEY2
from pixie.screens.param_screen import ParamDef
from pixie.widgets import LineChart, RadarPulse, ScrollableTable, SignalMeter
from tools.wifi._airodump import parse_airodump_csv
from tools.wifi._iface import enter_monitor_mode, exit_monitor_mode

if TYPE_CHECKING:
    from flint.core.context import FlintContext

_HEADER_H = HEADER_H
_PAD_X = 4
_PAD_Y = 2
_CONTENT_TOP = _HEADER_H + _PAD_Y
_ACTION_BAR_BOTTOM_OFFSET = ACTION_BAR_H + 1
_ROW_H = 14

_CSV_PREFIX = "/tmp/flint_devfinder"
_POLL_INTERVAL = 0.5

# RSSI -> beep mapping (docs/superpowers/specs/2026-12-11-device-finder-design.md)
_MIN_DBM = -90.0
_MAX_DBM = -35.0
_MAX_INTERVAL_S = 1.4
_MIN_INTERVAL_S = 0.12
_MIN_FREQ_HZ = 700
_MAX_FREQ_HZ = 1800
_BEEP_DURATION_MS = 80
_MAX_CHART_SAMPLES = 60


def rssi_to_beep(rssi: "int | float | None") -> tuple[float, int]:
    """Map an RSSI reading to (interval_seconds, freq_hz) for the hunt beep.

    None (no reading) and anything at/below _MIN_DBM gets the slowest,
    lowest-pitched beep. At/above _MAX_DBM gets the fastest, highest-pitched
    ("FOUND") beep. Linear in between, clamped.
    """
    if rssi is None:
        return _MAX_INTERVAL_S, _MIN_FREQ_HZ
    frac = (float(rssi) - _MIN_DBM) / (_MAX_DBM - _MIN_DBM)
    frac = max(0.0, min(1.0, frac))
    interval = _MAX_INTERVAL_S + (_MIN_INTERVAL_S - _MAX_INTERVAL_S) * frac
    freq = round(_MIN_FREQ_HZ + (_MAX_FREQ_HZ - _MIN_FREQ_HZ) * frac)
    return interval, freq


@flint_tool
class DeviceFinder(NavigationMixin):
    id = "device_finder"
    name = "Device Finder"
    category = "WiFi"
    icon = chr(0xF1EB)  # fa-wifi
    help_text = """\
Find a Wi-Fi device by walking toward it — pick a network (hidden ones
show up too) or one of its connected clients, then listen: the beep
speeds up and rises in pitch as you get closer.

# Controls
OK / 4  Open the selected network's clients
5       Hunt the selected network directly (it may be the device itself)
▲▼      Scroll
ESC     Exit
"""

    cli_params: list[ParamDef] = []

    def __init__(self) -> None:
        self._gate = MonitorSourceGate()
        self._lock = threading.Lock()
        self._ctx: "FlintContext | None" = None
        self._aps: dict[str, dict] = {}
        self._clients: list[dict] = []
        self._running = False
        self._error: str | None = None
        self._selected_network = 0
        self._selected_client = 0
        self._net_table: ScrollableTable | None = None
        self._cli_table: ScrollableTable | None = None
        self._spawn_thread: threading.Thread | None = None
        self._mon_iface: str | None = None
        self._iface: str = ""
        self._hunt_target: dict | None = None
        self._hunt_active = False
        self._hunt_thread: threading.Thread | None = None
        self._hunt_view = "meter"
        self._samples: deque[float] = deque(maxlen=_MAX_CHART_SAMPLES)
        self._last_rssi: "int | None" = None
        self._last_interval: float = _MAX_INTERVAL_S

    def init(self, ctx: "FlintContext") -> None:
        self._gate.check(ctx)
        self._ctx = ctx
        self._running = True
        self._error = None
        self._aps = {}
        self._clients = []
        self._selected_network = 0
        self._selected_client = 0
        self._nav_init("networks")
        mac_w = int(_default_font(Theme().font_size_xs).getlength("00:11:22:33:44:55")) + 8
        self._net_table = ScrollableTable(
            columns=["BSSID", "ESSID", "CH", "ENC"],
            col_widths=[mac_w, 108, 28, 40],
        )
        self._cli_table = ScrollableTable(
            columns=["MAC", "VENDOR", "PWR", "PKTS"],
            col_widths=[mac_w, 92, 36, 38],
        )
        ifaces = ctx.hal.sys_net_interfaces() or []
        self._iface = next((i for i in ifaces if i.startswith("wlan")), ifaces[0] if ifaces else "wlan0")
        threading.Thread(target=self._worker, args=(self._iface,), daemon=True).start()

    def _worker(self, iface: str) -> None:
        try:
            if not iface:
                self._error = "No wlan interface"
                self._running = False
                return

            self._mon_iface = enter_monitor_mode(self._ctx, iface)

            argv = [
                "airodump-ng", self._mon_iface,
                "--write", _CSV_PREFIX,
                "--output-format", "csv",
                "--write-interval", "1",
                "-a",
            ]
            self._spawn_thread = threading.Thread(
                target=self._ctx.hal.sys_spawn,
                args=(argv, lambda _: None, lambda: not self._running),
                daemon=True,
            )
            self._spawn_thread.start()

            while self._running:
                csv_files = sorted(glob.glob(_CSV_PREFIX + "*.csv"))
                if csv_files:
                    clients, aps = parse_airodump_csv(csv_files[-1])
                    with self._lock:
                        self._clients = clients
                        self._aps = aps
                time.sleep(_POLL_INTERVAL)

        except Exception as e:
            self._error = str(e)[:40]
        finally:
            self._running = False

    def deinit(self, ctx: "FlintContext") -> None:
        self._running = False
        self._stop_hunt()
        if self._spawn_thread and self._spawn_thread.is_alive():
            self._spawn_thread.join(timeout=5.0)
        self._spawn_thread = None
        if self._mon_iface:
            try:
                exit_monitor_mode(ctx, self._mon_iface)
            except Exception:
                pass
            self._mon_iface = None

    def cli_run(
        self,
        ctx: Any,
        args: dict,
        emit: Callable[[dict], None],
        should_stop: Callable[[], bool],
    ) -> None:
        if self._running:
            emit({"type": "line", "text": "device finder is already running"})
            return

        self._ctx = ctx
        self._running = True
        self._error = None
        self._aps = {}
        self._clients = []
        ifaces = ctx.hal.sys_net_interfaces() or []
        self._iface = next((i for i in ifaces if i.startswith("wlan")), ifaces[0] if ifaces else "wlan0")
        threading.Thread(target=self._worker, args=(self._iface,), daemon=True).start()
        emit({"type": "line", "text": f"device finder starting: iface={self._iface}"})

        reported = 0
        while self._running and not should_stop():
            with self._lock:
                count = len(self._aps)
            if count != reported:
                emit({"type": "line", "text": f"networks seen: {count}"})
                reported = count
            time.sleep(0.5)

        self.deinit(ctx)

        error = self._error
        if error:
            emit({"type": "line", "text": f"error: {error}"})
        with self._lock:
            aps = dict(self._aps)
            clients = list(self._clients)
        emit({"type": "result", "data": {"aps": aps, "clients": clients}})

    # ---- data helpers ----

    def _networks(self) -> list[tuple[str, dict]]:
        with self._lock:
            return sorted(self._aps.items())

    def _selected_network_bssid(self) -> "str | None":
        networks = self._networks()
        if 0 <= self._selected_network < len(networks):
            return networks[self._selected_network][0]
        return None

    def _network_clients(self, bssid: "str | None") -> list[dict]:
        if not bssid:
            return []
        with self._lock:
            return [c for c in self._clients if c["bssid"] == bssid]

    def _clamp_table_scroll(self, table: ScrollableTable, selected: int, rect_h: int) -> None:
        max_rows = max(1, (rect_h - _ROW_H) // _ROW_H)
        if selected < table.scroll_offset:
            table.scroll_offset = selected
        elif selected >= table.scroll_offset + max_rows:
            table.scroll_offset = selected - max_rows + 1

    # ---- render ----

    def render(self, c: "ScaledDraw", img, theme=None) -> None:
        if self._gate.blocked:
            self._gate.render(c, img, theme or Theme())
            return
        _t = theme or Theme()
        w, h = img.width, img.height
        font_sm = _default_font(_t.font_size_sm)
        font_xs = _default_font(_t.font_size_xs)

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)
        title = {"networks": "NETWORKS", "clients": "CLIENTS", "hunt": "HUNT"}[self.current_view]
        draw_tool_header(c, img, title, title_color=_t.accent, bg_color=_t.status_bg)

        if self._error:
            c.text((_PAD_X, _CONTENT_TOP + 4), f"ERR: {self._error}", font=font_xs, fill=ERROR)
            render_key_hints(c, img, [("ESC", "Exit")], text_color=_t.muted)
            return

        content_top = _CONTENT_TOP
        content_h = h - content_top - _ACTION_BAR_BOTTOM_OFFSET

        if self.current_view == "networks":
            self._render_networks(c, img, content_top, content_h, w, font_xs, _t)
        elif self.current_view == "clients":
            self._render_clients(c, img, content_top, content_h, w, font_xs, _t)
        else:
            self._render_hunt(c, img, content_top, content_h, w, font_sm, font_xs, _t)

    def _render_networks(self, c, img, content_top, content_h, w, font_xs, _t) -> None:
        networks = self._networks()
        if not networks:
            c.text(
                (_PAD_X, content_top + 8),
                "Scanning for networks..." if self._running else "No networks found",
                font=font_xs,
                fill=WARNING if self._running else _t.muted,
            )
        else:
            rows = []
            for bssid, ap in networks:
                rows.append([
                    bssid[-8:],
                    (ap.get("essid") or "<hidden>")[:13],
                    str(ap.get("channel", 0)),
                    (ap.get("encryption") or "?")[:4],
                ])
            assert self._net_table is not None
            self._net_table.rows = rows
            self._net_table.selected_index = self._selected_network
            self._clamp_table_scroll(self._net_table, self._selected_network, content_h)
            self._net_table.render(c, img, rect=(0, content_top, w, content_h))

        render_action_bar(
            c, img, ["Open", "Hunt"],
            base_centers=self._ctx.capabilities.action_slot_centers,
            key_labels=self._ctx.capabilities.action_slot_key_labels,
        )

    def _render_clients(self, c, img, content_top, content_h, w, font_xs, _t) -> None:
        bssid = self._selected_network_bssid()
        clients = self._network_clients(bssid)
        if not clients:
            c.text(
                (_PAD_X, content_top + 8),
                "No devices connected to this network yet",
                font=font_xs,
                fill=_t.muted,
            )
        else:
            rows = [
                [cl["mac"][-8:], (cl["vendor"] or "Unknown")[:12], str(cl["power"]), str(cl["packets"])]
                for cl in clients
            ]
            assert self._cli_table is not None
            self._cli_table.rows = rows
            self._cli_table.selected_index = self._selected_client
            self._clamp_table_scroll(self._cli_table, self._selected_client, content_h)
            self._cli_table.render(c, img, rect=(0, content_top, w, content_h))

        render_action_bar(
            c, img, ["Hunt", "Net"],
            base_centers=self._ctx.capabilities.action_slot_centers,
            key_labels=self._ctx.capabilities.action_slot_key_labels,
        )

    def _render_hunt(self, c, img, content_top, content_h, w, font_sm, font_xs, _t) -> None:
        pass  # implemented in Task 6

    # ---- input ----

    def on_key(self, ctx: "FlintContext", key: str) -> "str | None":
        if self._gate.blocked:
            return self._gate.on_key(ctx, key)

        view = self.current_view

        if view == "networks":
            return self._on_key_networks(key)
        if view == "clients":
            return self._on_key_clients(key)
        return self._on_key_hunt(key)

    def _on_key_networks(self, key: str) -> "str | None":
        if key == KEY1:
            key = "OK"
        networks = self._networks()
        if key == "OK":
            if networks:
                self._selected_client = 0
                self._nav_push("clients")
        elif key == KEY2:
            if networks:
                bssid, ap = networks[self._selected_network]
                self._start_hunt("ap", bssid, ap.get("essid") or "<hidden>")
        elif key == "UP":
            self._selected_network = max(0, self._selected_network - 1)
        elif key == "DOWN":
            self._selected_network = min(max(0, len(networks) - 1), self._selected_network + 1)
        elif key == "BACK":
            return self._nav_pop()
        return None

    def _on_key_clients(self, key: str) -> "str | None":
        if key == KEY1:
            key = "OK"
        bssid = self._selected_network_bssid()
        clients = self._network_clients(bssid)
        if key == "OK":
            if clients and 0 <= self._selected_client < len(clients):
                cl = clients[self._selected_client]
                self._start_hunt("client", cl["mac"], cl["mac"])
        elif key == KEY2:
            networks = self._networks()
            if 0 <= self._selected_network < len(networks):
                nb, ap = networks[self._selected_network]
                self._start_hunt("ap", nb, ap.get("essid") or "<hidden>")
        elif key == "UP":
            self._selected_client = max(0, self._selected_client - 1)
        elif key == "DOWN":
            self._selected_client = min(max(0, len(clients) - 1), self._selected_client + 1)
        elif key == "BACK":
            return self._nav_pop()
        return None

    def _on_key_hunt(self, key: str) -> "str | None":
        return None  # implemented in Task 6

    # ---- hunt (stubs filled in Task 6) ----

    def _start_hunt(self, kind: str, mac: str, label: str) -> None:
        self._hunt_target = {"kind": kind, "mac": mac, "label": label}
        self._nav_push("hunt")

    def _stop_hunt(self) -> None:
        self._hunt_active = False
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_device_finder.py -v`
Expected: PASS (7 tests)

- [ ] **Step 5: Registry/contract check**

Run: `make test`
Expected: all tests pass, including the registry's automatic contract
validation picking up `device_finder` alongside every other tool.

- [ ] **Step 6: Lint**

Run: `make lint`
Expected: clean

- [ ] **Step 7: Commit**

```bash
git add tools/wifi/device_finder.py tests/test_device_finder.py
git commit -m "$(cat <<'EOF'
feat(wifi): add Device Finder tool (networks view)

Passive monitor-mode scan (airodump-ng, same mechanism as
station_scan.py) listing networks including hidden ones. Clients and
hunt views land in follow-up commits.

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
EOF
)"
```

---

### Task 4: Clients view rendering and tests

**Files:**
- Modify: `tools/wifi/device_finder.py` (already structurally complete from Task 3 — this task only adds tests that exercise the clients view with data)
- Test: `tests/test_device_finder.py`

The `_render_clients`/`_on_key_clients` code already exists from Task 3; this
task is pure test coverage to lock the behavior in before Task 6 builds Hunt
on top of it.

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_device_finder.py`:

```python
def _inject_one_network_with_client(tool) -> None:
    tool._aps = {
        "AA:BB:CC:DD:EE:01": {"essid": "FlintLab", "channel": 6, "encryption": "WPA2", "power": -45},
    }
    tool._clients = [
        {"mac": "11:22:33:44:55:66", "bssid": "AA:BB:CC:DD:EE:01", "power": -55,
         "packets": 10, "probes": [], "vendor": "Apple", "essid": "FlintLab"},
    ]


def test_render_clients_view_does_not_raise(tool, ctx):
    tool.init(ctx)
    _inject_one_network_with_client(tool)
    tool._nav_push("clients")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_clients_view_empty_state_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool._aps = {"AA:BB:CC:DD:EE:01": {"essid": "FlintLab", "channel": 6, "encryption": "WPA2", "power": -45}}
    tool._nav_push("clients")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_on_key_back_from_clients_returns_to_networks(tool, ctx):
    tool.init(ctx)
    _inject_one_network_with_client(tool)
    tool._nav_push("clients")
    result = tool.on_key(ctx, "BACK")
    assert result is None
    assert tool.current_view == "networks"
    tool.deinit(ctx)
```

- [ ] **Step 2: Run to verify current behavior**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_device_finder.py -v`
Expected: PASS already (the Clients view was written in Task 3) — this step
is a sanity check, not a red-green cycle, since the implementation predates
the test here. If anything fails, fix `_render_clients`/`_on_key_clients`
before moving on.

- [ ] **Step 3: Commit**

```bash
git add tests/test_device_finder.py
git commit -m "$(cat <<'EOF'
test(wifi): cover Device Finder's clients view

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
EOF
)"
```

---

### Task 5: `rssi_to_beep` unit tests

**Files:**
- Test: `tests/test_device_finder.py`

`rssi_to_beep()` already exists (Task 3) as a pure function — lock its
behavior with direct unit tests before it's wired into a thread in Task 6,
where it becomes much harder to test precisely.

- [ ] **Step 1: Write the tests**

Add to `tests/test_device_finder.py`:

```python
from tools.wifi.device_finder import rssi_to_beep


def test_rssi_to_beep_no_reading_is_slowest_lowest():
    interval, freq = rssi_to_beep(None)
    assert interval == 1.4
    assert freq == 700


def test_rssi_to_beep_at_floor_is_slowest_lowest():
    interval, freq = rssi_to_beep(-90)
    assert interval == 1.4
    assert freq == 700


def test_rssi_to_beep_below_floor_clamped():
    interval, freq = rssi_to_beep(-110)
    assert interval == 1.4
    assert freq == 700


def test_rssi_to_beep_at_ceiling_is_fastest_highest():
    interval, freq = rssi_to_beep(-35)
    assert abs(interval - 0.12) < 1e-9
    assert freq == 1800


def test_rssi_to_beep_above_ceiling_clamped():
    interval, freq = rssi_to_beep(-10)
    assert abs(interval - 0.12) < 1e-9
    assert freq == 1800


def test_rssi_to_beep_midpoint():
    interval, freq = rssi_to_beep(-62.5)  # halfway between -90 and -35
    assert abs(interval - 0.76) < 0.01
    assert 1200 <= freq <= 1300
```

- [ ] **Step 2: Run the tests**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_device_finder.py -k rssi_to_beep -v`
Expected: PASS (6 tests) — `rssi_to_beep` was already implemented in Task 3,
so this should go straight to green.

- [ ] **Step 3: Commit**

```bash
git add tests/test_device_finder.py
git commit -m "$(cat <<'EOF'
test(wifi): lock in Device Finder's RSSI-to-beep mapping

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
EOF
)"
```

---

### Task 6: Hunt view — beep thread, SignalMeter/RadarPulse/LineChart

**Files:**
- Modify: `tools/wifi/device_finder.py`
- Test: `tests/test_device_finder.py`

This fills in `_render_hunt`, `_on_key_hunt`, `_start_hunt`, `_stop_hunt`,
and adds `_lookup_rssi`/`_hunt_loop`.

**Deliberate simplification vs. the spec text:** the spec's prose describes
"re-invoking airodump with `--write-interval 1` the moment Hunt is entered."
Task 3 already starts `airodump-ng` with `--write-interval 1` for the whole
tool lifetime instead — restarting a long-running subprocess mid-flow to
change one flag is real complexity (kill, wait, respawn, handle the gap)
for no behavioral upside, since writing the CSV every second is cheap
regardless of which view is showing. Same end state, fewer moving parts.

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_device_finder.py`:

```python
def test_start_hunt_on_ap_sets_target_and_pushes_hunt_view(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.device_finder.time.sleep", lambda s: None)
    tool.init(ctx)
    tool._aps = {"AA:BB:CC:DD:EE:01": {"essid": "FlintLab", "channel": 6, "encryption": "WPA2", "power": -45}}
    tool.on_key(ctx, "KEY2")
    assert tool.current_view == "hunt"
    assert tool._hunt_target == {"kind": "ap", "mac": "AA:BB:CC:DD:EE:01", "label": "FlintLab"}
    tool.deinit(ctx)


def test_start_hunt_on_client_from_clients_view(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.device_finder.time.sleep", lambda s: None)
    tool.init(ctx)
    _inject_one_network_with_client(tool)
    tool._nav_push("clients")
    tool.on_key(ctx, "OK")
    assert tool.current_view == "hunt"
    assert tool._hunt_target == {"kind": "client", "mac": "11:22:33:44:55:66", "label": "11:22:33:44:55:66"}
    tool.deinit(ctx)


def test_hunt_loop_reads_live_rssi_from_aps(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.device_finder.time.sleep", lambda s: None)
    tool.init(ctx)
    tool._aps = {"AA:BB:CC:DD:EE:01": {"essid": "FlintLab", "channel": 6, "encryption": "WPA2", "power": -40}}
    tool._start_hunt("ap", "AA:BB:CC:DD:EE:01", "FlintLab")
    time.sleep(0.05)
    assert tool._last_rssi == -40
    tool.deinit(ctx)


def test_hunt_loop_no_reading_when_target_missing(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.device_finder.time.sleep", lambda s: None)
    tool.init(ctx)
    tool._start_hunt("ap", "AA:BB:CC:DD:EE:99", "Ghost")
    time.sleep(0.05)
    assert tool._last_rssi is None
    tool.deinit(ctx)


def test_render_hunt_meter_view_does_not_raise(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.device_finder.time.sleep", lambda s: None)
    tool.init(ctx)
    tool._aps = {"AA:BB:CC:DD:EE:01": {"essid": "FlintLab", "channel": 6, "encryption": "WPA2", "power": -40}}
    tool._start_hunt("ap", "AA:BB:CC:DD:EE:01", "FlintLab")
    time.sleep(0.05)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_hunt_chart_view_does_not_raise(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.device_finder.time.sleep", lambda s: None)
    tool.init(ctx)
    tool._aps = {"AA:BB:CC:DD:EE:01": {"essid": "FlintLab", "channel": 6, "encryption": "WPA2", "power": -40}}
    tool._start_hunt("ap", "AA:BB:CC:DD:EE:01", "FlintLab")
    time.sleep(0.05)
    tool.on_key(ctx, "KEY1")  # toggle to chart view
    assert tool._hunt_view == "chart"
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_on_key_back_from_hunt_stops_beeper_and_returns(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.device_finder.time.sleep", lambda s: None)
    tool.init(ctx)
    _inject_one_network_with_client(tool)
    tool._nav_push("clients")
    tool.on_key(ctx, "OK")
    assert tool.current_view == "hunt"
    tool.on_key(ctx, "BACK")
    assert tool.current_view == "clients"
    assert tool._hunt_active is False
    tool.deinit(ctx)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_device_finder.py -k hunt -v`
Expected: FAIL — `_hunt_target` stays unset by `_start_hunt` beyond the
stub, `_last_rssi` never updates (no `_hunt_loop` thread started yet), and
`_render_hunt`/`_on_key_hunt` are no-ops.

- [ ] **Step 3: Implement the Hunt view**

In `tools/wifi/device_finder.py`, replace the `_render_hunt` stub:

```python
    def _render_hunt(self, c, img, content_top, content_h, w, font_sm, font_xs, _t) -> None:
        target = self._hunt_target
        label = (target["label"][:26] if target else "?")
        c.text((_PAD_X, content_top), label, font=font_sm, fill=_t.accent)

        rssi = self._last_rssi
        interval = self._last_interval
        found = rssi is not None and rssi >= _MAX_DBM

        area_top = content_top + 16
        area_h = content_h - 16

        if self._hunt_view == "chart":
            with self._lock:
                samples = list(self._samples)
            if len(samples) >= 2:
                chart = LineChart(samples=samples, label="dBm", color=_t.accent)
                chart.render(c, img, (_PAD_X, area_top, w - _PAD_X * 2, area_h))
            else:
                c.text((_PAD_X, area_top + 4), "COLLECTING DATA...", font=font_sm, fill=_t.muted)
        else:
            meter_h = 14
            # lo/hi match this module's own _MIN_DBM/_MAX_DBM, not the
            # widget's default (-110/-40) — the meter's WEAK/FAIR/STRONG
            # word must agree with what the beep is doing, not use a
            # different scale that happens to also produce a color.
            SignalMeter(dbm=float(rssi) if rssi is not None else None, lo=_MIN_DBM, hi=_MAX_DBM).render(
                c, img, (_PAD_X, area_top, w - _PAD_X * 2, meter_h)
            )
            pulse_top = area_top + meter_h + 4
            pulse_h = area_h - meter_h - 4
            if pulse_h > 10:
                phase = (time.monotonic() % interval) / interval
                RadarPulse(phase=phase, color=_t.accent).render(
                    c, img, (_PAD_X, pulse_top, w - _PAD_X * 2, pulse_h)
                )
            if found:
                found_w = int(c.textlength("FOUND!", font=font_sm))
                c.text(((w - found_w) // 2, pulse_top + 2), "FOUND!", font=font_sm, fill=SUCCESS)

        render_action_bar(
            c, img, ["Chart"],
            base_centers=self._ctx.capabilities.action_slot_centers,
            key_labels=self._ctx.capabilities.action_slot_key_labels,
        )
```

Replace the `_on_key_hunt` stub:

```python
    def _on_key_hunt(self, key: str) -> "str | None":
        if key == KEY1:
            self._hunt_view = "chart" if self._hunt_view == "meter" else "meter"
        elif key == "BACK":
            self._stop_hunt()
            return self._nav_pop()
        return None
```

Replace `_start_hunt`/`_stop_hunt`, and add `_lookup_rssi`/`_hunt_loop`:

```python
    def _lookup_rssi(self) -> "int | None":
        target = self._hunt_target
        if target is None:
            return None
        with self._lock:
            if target["kind"] == "ap":
                ap = self._aps.get(target["mac"])
                return ap["power"] if ap else None
            return next((c["power"] for c in self._clients if c["mac"] == target["mac"]), None)

    def _hunt_loop(self) -> None:
        while self._hunt_active:
            rssi = self._lookup_rssi()
            interval, freq = rssi_to_beep(rssi)
            self._last_rssi = rssi
            self._last_interval = interval
            with self._lock:
                self._samples.append(float(rssi) if rssi is not None else -100.0)
            started = time.monotonic()
            try:
                self._ctx.hal.sound_beep(freq, _BEEP_DURATION_MS)
            except Exception:
                pass
            elapsed = time.monotonic() - started
            time.sleep(max(0.0, interval - elapsed))

    def _start_hunt(self, kind: str, mac: str, label: str) -> None:
        self._hunt_target = {"kind": kind, "mac": mac, "label": label}
        with self._lock:
            self._samples.clear()
        self._last_rssi = None
        self._last_interval = _MAX_INTERVAL_S
        self._hunt_view = "meter"
        self._hunt_active = True
        self._hunt_thread = threading.Thread(target=self._hunt_loop, daemon=True)
        self._hunt_thread.start()
        self._nav_push("hunt")

    def _stop_hunt(self) -> None:
        self._hunt_active = False
        if self._hunt_thread and self._hunt_thread.is_alive():
            self._hunt_thread.join(timeout=2.0)
        self._hunt_thread = None
```

(This replaces the two stub methods from Task 3, not adds alongside them —
there should be exactly one `_start_hunt` and one `_stop_hunt` in the file
afterward.)

- [ ] **Step 4: Run the tests to verify they pass**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_device_finder.py -v`
Expected: PASS (all tests in the file)

- [ ] **Step 5: Full test suite and lint**

Run: `make test && make lint`
Expected: clean. Pay attention to `tests/test_action_bar_labels.py` and
`tests/test_daemon_guard.py` specifically — both are guard tests that scan
`tools/` for exactly the patterns this task introduces (action-bar label
literals, `threading.Thread(...)` calls).

- [ ] **Step 6: Commit**

```bash
git add tools/wifi/device_finder.py tests/test_device_finder.py
git commit -m "$(cat <<'EOF'
feat(wifi): add Device Finder's hunt view

Beep interval/pitch track the target's live RSSI (rssi_to_beep),
with a SignalMeter + RadarPulse for silent/visual feedback and a
LineChart trend view (KEY1 toggles), carried over from sigmon.py.

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
EOF
)"
```

---

### Task 7: Remove `sigmon.py` and its references

**Files:**
- Delete: `tools/wifi/sigmon.py`, `tests/test_sigmon.py`
- Modify: `README.md`, `docs/roadmap-features.md`, `tools/scripts/capture_screenshots.py`

Device Finder's hunt view now covers everything `sigmon.py` did (RSSI line
chart over time) plus manual target selection, hidden-network support, and
audio. Keeping both means two tools tracking Wi-Fi RSSI through two
different mechanisms for the same purpose — see the design spec's
"Why passive monitor mode" section for the full reasoning.

- [ ] **Step 1: Delete the tool and its test**

```bash
git rm tools/wifi/sigmon.py tests/test_sigmon.py
```

- [ ] **Step 2: Update `README.md`**

In `README.md`, replace the `sigmon` row:

```diff
-| `sigmon` | Signal strength monitor |
+| `device_finder` | Find a Wi-Fi device by proximity (beep + signal meter) |
```

- [ ] **Step 3: Update `docs/roadmap-features.md`**

In `docs/roadmap-features.md`, update the "Real-time RSSI Monitor" row to
point at the tool that now owns this capability:

```diff
-| 1.3 | Real-time RSSI Monitor | ✅ | 🟢 | `tools/wifi/sigmon.py` |
+| 1.3 | Real-time RSSI Monitor | ✅ | 🟢 | `tools/wifi/device_finder.py` (superseded sigmon.py 2026-12-11) |
```

- [ ] **Step 4: Update `tools/scripts/capture_screenshots.py`**

Replace the `_TO_SIGMON` nav helper:

```diff
-_TO_TETRIS = nav_to("Games", "tetris")
-# Signal Monitor / Station Scan: auto-start on open
-_TO_SIGMON = nav_to("WiFi", "sigmon")
+_TO_TETRIS = nav_to("Games", "tetris")
+# Station Scan: auto-start on open
 _TO_STATION_SCAN = nav_to("WiFi", "station_scan")
```

And update the screenshot entry that referenced it:

```diff
-    (
-        Shot(
-            slug="10_signal_monitor",
-            title="Signal Monitor",
-            description="Real-time RSSI line chart: signal strength over time for nearby APs.",
-            screen_type="RichOutputScreen",
-            category="WiFi",
-            tags=["sigmon", "rssi", "line-chart", "wifi"],
-        ),
-        _TO_SIGMON,
-    ),
+    (
+        Shot(
+            slug="10_device_finder",
+            title="Device Finder",
+            description="Find a Wi-Fi device by proximity: a beep that speeds up as you get closer.",
+            screen_type="RichOutputScreen",
+            category="WiFi",
+            tags=["device-finder", "rssi", "hunt", "wifi"],
+        ),
+        nav_to("WiFi", "device_finder"),
+    ),
```

- [ ] **Step 5: Confirm sigmon is gone from the test suite and registry**

Run: `grep -rn "sigmon" --include="*.py" --include="*.md" . | grep -v ".claude/worktrees"`
Expected: no output (every reference removed)

- [ ] **Step 6: Run the full suite**

Run: `make test`
Expected: PASS — in particular, the registry's auto-discovery test should
no longer see a `sigmon` id, and should see `device_finder`.

- [ ] **Step 7: Lint**

Run: `make lint`
Expected: clean

- [ ] **Step 8: Commit**

```bash
git add README.md docs/roadmap-features.md tools/scripts/capture_screenshots.py
git commit -m "$(cat <<'EOF'
chore(wifi): retire sigmon.py in favor of Device Finder

sigmon's one job — an RSSI line chart for a Wi-Fi target over time —
is now part of device_finder.py's hunt view (KEY1 toggles the same
chart), which also adds manual target selection, hidden-network
support, and audio feedback. See
docs/superpowers/specs/2026-12-11-device-finder-design.md.

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
EOF
)"
```

---

### Task 8: Final verification

**Files:** none (verification only)

- [ ] **Step 1: Full test suite**

Run: `make test`
Expected: PASS, zero failures, zero skips introduced by this change.

- [ ] **Step 2: Full lint**

Run: `make lint`
Expected: clean — ruff, mypy, import-linter, and all custom guards
(`draw-guard`, `shell-override-guard`, `key-hint-guard`, `raw-color-guard`,
`daemon-guard`).

- [ ] **Step 3: Confirm the tool is reachable in the emulator**

Run: `make run` (or if already running, skip) and navigate to
WiFi → Device Finder from the menu. Confirm it opens without a crash and
shows either the monitor-mode-unavailable gate screen or the networks list
(mock HAL has no USB dongle plugged in, by design — the gate screen is the
expected state in the emulator; this is the "does it open" check, not a
full hardware test per AGENTS.md's CLI-first verification order).

- [ ] **Step 4: Final commit (if Step 3 required any fix)**

Only if Step 3 surfaced a problem — fix it, re-run Steps 1-3, then:

```bash
git add -A
git commit -m "$(cat <<'EOF'
fix(wifi): <describe the fix>

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
EOF
)"
```

---

## PR description checklist (for whoever opens the PR)

Per AGENTS.md's PR-description convention, list every tool affected:

- **Directly affected:** `tools/wifi/device_finder.py` (new),
  `tools/wifi/sigmon.py` (removed), `tools/wifi/station_scan.py` (refactor
  only — imports from the new `_airodump.py`, no behavior change),
  `tools/wifi/wifi_scan.py` (one-line render fix for hidden SSIDs).
- **Indirectly affected:** none — no HAL, `pixie/` widget, or `flint/ui/`
  changes; `sound_beep`, `enter_monitor_mode`/`exit_monitor_mode`,
  `MonitorSourceGate`, `SignalMeter`, `RadarPulse`, `LineChart`,
  `ScrollableTable`, `NavigationMixin` are all used as they exist today.

## Follow-up (not part of this plan)

Once this ships, open a GitHub issue in `flintdevices/issues-internal` for
the Radio Detector (raw 2.4 GHz per-channel RF energy, no packet decoding) —
it needs a real-hardware spike on the CYW43439 chip before it can even be
designed, per the design spec's "Out of scope" section.
