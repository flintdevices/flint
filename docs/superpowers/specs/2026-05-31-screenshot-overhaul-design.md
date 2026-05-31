# Screenshot Overhaul — Design Spec

**Date:** 2026-05-31
**Scope:** `tools/scripts/capture_screenshots.py` + `flint/hal/mock/sys_.py`

## Problem

The current 16-shot set is dominated by repetitive parameter forms and low-value screens (Settings, About, category carousels). It under-represents the most visually compelling aspect of flint: active offensive tools running in real time with live counters and structured output.

Additionally, the mock HAL `sys_exec` falls through to `subprocess.run`, so attack tools that depend on `aireplay-ng`, `mdk4`, etc. immediately fail — STATUS screens show an error instead of a live attack state.

## Goals

1. Produce a tighter, higher-impact set of screenshots that shows what flint actually does.
2. Enable "attack in progress" screenshots without requiring real hardware or installed binaries.
3. Keep the script fully automated and reproducible.

---

## Part 1 — MockSysHAL binary simulation

### Change

Extend `MockSysHAL.exec()` in `flint/hal/mock/sys_.py` to intercept known offensive binaries and sleep for a fixed duration instead of calling the real process.

```python
_MOCK_SLEEP_BINARIES = {
    "aireplay-ng",
    "mdk4",
    "airodump-ng",
    "hcxdumptool",
    "tshark",
    "hostapd",
    "dnsmasq",
}

def exec(self, argv: list[str]) -> tuple[int, str]:
    if not argv:
        return (-1, "")
    binary = Path(argv[0]).name
    if binary in _MOCK_SLEEP_BINARIES:
        time.sleep(10)   # long enough for the screenshot settle window
        return (0, "")
    try:
        result = subprocess.run(argv, capture_output=True, text=True, timeout=10)
        return (result.returncode, result.stdout + result.stderr)
    except Exception as e:
        return (-1, str(e))
```

**Why 10 seconds:** the script's settle window for attack shots is 6s (same as ping/wifi-scan). The mock must outlive the settle window so `_running=True` during capture. After `sys_exec` returns, the worker sets `_running=False` — but capture is done by then.

**No behaviour change for non-intercepted binaries.** Existing tests are unaffected.

---

## Part 2 — New SHOTS list

### Removed (11 shots)

| Slug | Reason |
|------|--------|
| `02_category_wifi` | Generic menu, low impact |
| `03_category_net` | Generic menu, low impact |
| `04_shell_tools_submenu` | Too specific, not marketing-relevant |
| `05_param_ping` | Repetitive form |
| `06_param_nmap` | Repetitive form |
| `07_param_airodump` | Repetitive form |
| `08_param_deauth` | Repetitive form |
| `09_param_bleah` | Repetitive form |
| `10_output_ping` | Plain text output, no visual differentiation |
| `15_settings` | No marketing value |
| `16_about` | No marketing value |

### Kept (5 shots, renumbered)

| New slug | Old slug | Title |
|----------|----------|-------|
| `01_home_carousel` | same | Home — Categories |
| `02_wifi_scan` | `13_wifi_scan` | WiFi Scan |
| `03_ping_stats` | `11_rich_ping_stats` | Rich Output — Ping Stats |
| `04_ping_chart` | `12_rich_ping_chart` | Rich Output — Ping Chart |
| `05_sysmon_dashboard` | `14_sysmon_dashboard` | Sysmon — Dashboard |

### Added (4 shots)

| Slug | Tool | State captured |
|------|------|----------------|
| `06_deauth_running` | `wifi_deauth` | STATUS with `_running=True`, packet counter live |
| `07_beacon_spam_running` | `beacon_spam` | STATUS with `_running=True`, round counter live |
| `08_handshake_capture` | `handshake_capture` | CAPTURE state, EAPOL count |
| `09_probe_scan` | `probe_scan` | Live probe table with nearby device MACs |

---

## Part 3 — Navigation paths for new shots

### Category offsets (home carousel, 0-indexed)
- Bluetooth: 0, Games: 1, IR: 2, JS Interpreter: 3, Network: 4, WiFi: 5, System: 6

### WiFi tool offsets within WiFi carousel (regular tools, alpha-sorted, Settings last)
- 0: BEACON MONITOR
- 1: BEACON SPAM
- 2: DEAUTH
- 3: EAPOL Inject
- 4: Evil Portal
- 5: Evil Twin
- 6: EVIL TWIN DETECT
- 7: Handshake Capture
- 8: Karma Attack
- 9: MAC TRACKER
- 10: MULTI-SSID
- 11: PACKET MONITOR
- 12: PMKID Capture
- 13: PROBE SCAN
- 14: PWNAGOTCHI
- 15: Scan
- 16: Signal Monitor
- 17: Station Scan
- 18: WPA Crack
- 19: Settings

### Navigation sequences

All paths assume app starts at home carousel index 0 (Bluetooth).

```
_TO_WIFI = RIGHT×5 + OK                   # home→WiFi carousel

# 06_deauth_running
# WARN screen → OK → CONFIG (4 params: bssid/client/count/iface, all defaults OK)
# ParamScreen: focus starts on first field, DOWN×4 reaches RUN button
_TO_DEAUTH_STATUS = _TO_WIFI + RIGHT×2 + OK + DOWN×4 + OK
# settle: 6s (captures STATUS RUNNING during mock sleep)

# 07_beacon_spam_running
# WARN → OK → CONFIG (3 params: mode/channel/iface)
# DOWN×3 reaches RUN button
_TO_BEACON_STATUS = _TO_WIFI + RIGHT×1 + OK + DOWN×3 + OK
# settle: 6s

# 08_handshake_capture
# WARN → OK → CONFIG (5 params: iface/channel/bssid/output-dir/deauth)
# DOWN×5 reaches RUN button
_TO_HANDSHAKE_STATUS = _TO_WIFI + RIGHT×7 + OK + DOWN×5 + OK
# settle: 6s

# 09_probe_scan
# No WARN screen — opens directly as a live scan
_TO_PROBE_STATUS = _TO_WIFI + RIGHT×13 + OK
# settle: 4s (scan fills table)
```

### OUTPUT_SLUGS (settle window applies)
```python
OUTPUT_SLUGS = {
    "02_wifi_scan",
    "03_ping_stats",
    "04_ping_chart",
    "06_deauth_running",
    "07_beacon_spam_running",
    "08_handshake_capture",
    "09_probe_scan",
}
```

---

## Part 4 — File changes summary

| File | Change |
|------|--------|
| `flint/hal/mock/sys_.py` | Add `_MOCK_SLEEP_BINARIES` set + intercept in `exec()` |
| `tools/scripts/capture_screenshots.py` | Replace `SHOTS` list, update `OUTPUT_SLUGS`, add new nav paths |

No new files. No tool code changes. No test changes (mock intercept is transparent to existing tests since no test calls those binaries).

---

## Verification

After implementation:

1. `make test` — must pass clean (mock change is transparent to existing tests)
2. `make lint` — must pass clean
3. Run the capture script manually: `.venv/bin/python tools/scripts/capture_screenshots.py`
4. Verify 9 PNG files exist in `docs/screenshots/1x/` and `docs/screenshots/2x/`
5. Visually inspect `06_deauth_running.png` — must show "Status: RUNNING" and "Packets: N"
6. Visually inspect `07_beacon_spam_running.png` — must show "Status: RUNNING" and "Rounds: N"
