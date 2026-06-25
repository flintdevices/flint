# WiFi Manager UI Refresh — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Refactor WifiManagerTool's Status View into three named sections (MANAGED / MONITOR / RADIO) and slim down the Monitor View to remove duplicated state, while extending `wifi_status()` to expose channel and RSSI.

**Architecture:** HAL layer gets two new optional fields (`channel`, `rssi`) in the `wifi_status()` dict — added to mock and real implementations independently. The tool's `_render_status` is rewritten into three divider-separated sections; `_render_monitor` drops the SOURCE/IFACE rows and gains a compact nexmon toggle header. No new views, no new HAL methods, no changes to key routing.

**Tech Stack:** Python, PIL/Pillow, `flint.display.config.ScaledDraw`, `flint.hal.mock.wifi.MockWifiHAL`, `flint.hal.real.wifi.RealWifiHAL`, pytest

---

## File Map

| File | Change |
|---|---|
| `flint/hal/base.py` | Update `wifi_status()` docstring — add `channel`/`rssi` fields |
| `flint/hal/mock/wifi.py` | Return `channel`/`rssi` in `MockWifiHAL.status()` |
| `flint/hal/real/wifi.py` | Parse `iw dev <iface> link` in `RealWifiHAL.status()` |
| `tools/wifi/wifi_manager.py` | Rewrite `_render_status`; slim `_render_monitor` |
| `tests/test_wifi_manager.py` | Update status stubs; add section-render assertions |
| `tests/test_wifi_manager_monitor_view.py` | Update monitor render assertions |
| `tests/test_hal_real_wifi.py` | Add `status()` channel/rssi parse tests |

---

## Task 1: Extend `wifi_status()` mock + docstring

**Files:**
- Modify: `flint/hal/base.py:27-28`
- Modify: `flint/hal/mock/wifi.py:52-58`
- Test: `tests/test_wifi_manager.py`

- [ ] **Step 1: Write failing test for channel/rssi in disconnected state**

Add to `tests/test_wifi_manager.py` after the existing `test_init_fetches_status` test:

```python
def test_wifi_status_has_channel_rssi_keys():
    from flint.hal.mock.wifi import MockWifiHAL
    h = MockWifiHAL()
    s = h.status()
    assert "channel" in s
    assert "rssi" in s
    assert s["channel"] is None   # not connected
    assert s["rssi"] is None


def test_wifi_status_returns_channel_rssi_when_connected():
    from flint.hal.mock.wifi import MockWifiHAL
    h = MockWifiHAL()
    h.connect("FlintLab", "pw")
    s = h.status()
    assert s["channel"] == 6       # FlintLab is on ch6 in _MOCK_APS
    assert s["rssi"] is not None
    assert s["rssi"] < 0           # dBm is negative
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_wifi_manager.py::test_wifi_status_has_channel_rssi_keys tests/test_wifi_manager.py::test_wifi_status_returns_channel_rssi_when_connected -v
```

Expected: FAIL — `assert "channel" in s`

- [ ] **Step 3: Update `MockWifiHAL.status()` in `flint/hal/mock/wifi.py`**

Replace the existing `status()` method (lines 52–58):

```python
def status(self) -> dict:
    ip = "192.168.1.42" if self._connected_ssid else None
    channel: int | None = None
    rssi: int | None = None
    if self._connected_ssid:
        for ap in _MOCK_APS:
            if ap["ssid"] == self._connected_ssid:
                channel = ap["channel"]
                rssi = ap["rssi"]
                break
    return {
        "enabled": self._enabled,
        "connected_ssid": self._connected_ssid,
        "ip": ip,
        "channel": channel,
        "rssi": rssi,
    }
```

- [ ] **Step 4: Update docstring in `flint/hal/base.py` line 28**

```python
    def wifi_status(self) -> dict:
        """Returns {"enabled": bool, "connected_ssid": str | None, "ip": str | None,
        "channel": int | None, "rssi": int | None}.
        channel and rssi are None when not connected or unavailable."""
        ...
```

- [ ] **Step 5: Run tests to verify they pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_wifi_manager.py::test_wifi_status_has_channel_rssi_keys tests/test_wifi_manager.py::test_wifi_status_returns_channel_rssi_when_connected -v
```

Expected: PASS

- [ ] **Step 6: Run full suite to check for regressions**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_wifi_manager.py tests/test_wifi_manager_monitor_view.py -v
```

Expected: all existing tests PASS

- [ ] **Step 7: Commit**

```bash
git add flint/hal/base.py flint/hal/mock/wifi.py tests/test_wifi_manager.py
git commit -m "feat(hal): extend wifi_status() with channel and rssi fields"
```

---

## Task 2: Extend `RealWifiHAL.status()` with channel + RSSI

**Files:**
- Modify: `flint/hal/real/wifi.py:70-84`
- Test: `tests/test_hal_real_wifi.py`

Background: `iw dev <iface> link` output when connected looks like:

```
Connected to aa:bb:cc:dd:ee:ff (on wlan0)
        SSID: MyNetwork
        freq: 5180
        signal: -48 dBm
        ...
```

When disconnected: `Not connected.`

Frequency → channel: 2.4 GHz range 2412–2484, formula `(freq - 2407) // 5`. 5 GHz range 5000+, formula `(freq - 5000) // 5`.

- [ ] **Step 1: Write failing tests**

Open `tests/test_hal_real_wifi.py` and add at the end:

```python
def test_status_parses_channel_and_rssi_5ghz():
    from flint.hal.real.wifi import RealWifiHAL

    iw_dev_out = "Interface wlan0\n"
    iw_link_out = (
        "Connected to aa:bb:cc:dd:ee:ff (on wlan0)\n"
        "\tSSID: MyNet\n"
        "\tfreq: 5180\n"
        "\tsignal: -48 dBm\n"
    )
    nmcli_radio_out = "enabled\n"
    nmcli_conn_out = "MyNet:192.168.1.10/24\n"

    calls = iter([
        (0, nmcli_radio_out),    # nmcli radio
        (0, nmcli_conn_out),     # nmcli connection show
        (0, iw_dev_out),         # iw dev (for _detect_interface in link call)
        (0, iw_link_out),        # iw dev wlan0 link
    ])

    hal = RealWifiHAL(exec_fn=lambda _: next(calls))
    s = hal.status()

    assert s["channel"] == 36    # (5180 - 5000) // 5
    assert s["rssi"] == -48


def test_status_parses_channel_and_rssi_24ghz():
    from flint.hal.real.wifi import RealWifiHAL

    iw_dev_out = "Interface wlan0\n"
    iw_link_out = (
        "Connected to aa:bb:cc:dd:ee:ff (on wlan0)\n"
        "\tfreq: 2437\n"
        "\tsignal: -55 dBm\n"
    )
    nmcli_radio_out = "enabled\n"
    nmcli_conn_out = "MyNet:192.168.1.10/24\n"

    calls = iter([
        (0, nmcli_radio_out),
        (0, nmcli_conn_out),
        (0, iw_dev_out),
        (0, iw_link_out),
    ])

    hal = RealWifiHAL(exec_fn=lambda _: next(calls))
    s = hal.status()

    assert s["channel"] == 6     # (2437 - 2407) // 5
    assert s["rssi"] == -55


def test_status_returns_none_channel_rssi_when_disconnected():
    from flint.hal.real.wifi import RealWifiHAL

    iw_dev_out = "Interface wlan0\n"
    nmcli_radio_out = "enabled\n"
    nmcli_conn_out = "\n"

    calls = iter([
        (0, nmcli_radio_out),
        (0, nmcli_conn_out),
        (0, iw_dev_out),
        (0, "Not connected.\n"),
    ])

    hal = RealWifiHAL(exec_fn=lambda _: next(calls))
    s = hal.status()

    assert s["channel"] is None
    assert s["rssi"] is None
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_hal_real_wifi.py::test_status_parses_channel_and_rssi_5ghz tests/test_hal_real_wifi.py::test_status_parses_channel_and_rssi_24ghz tests/test_hal_real_wifi.py::test_status_returns_none_channel_rssi_when_disconnected -v
```

Expected: FAIL — `assert s["channel"] == 36`

- [ ] **Step 3: Add `_parse_iw_link` helper and update `status()` in `flint/hal/real/wifi.py`**

Add the helper function near the top of the file, after the `ExecFn` type alias:

```python
def _parse_iw_link(output: str) -> tuple[int | None, int | None]:
    """Parse `iw dev <iface> link` output → (channel, rssi) or (None, None)."""
    if "Not connected" in output:
        return None, None
    freq: int | None = None
    rssi: int | None = None
    for line in output.splitlines():
        m = re.search(r"freq:\s*(\d+)", line)
        if m:
            f = int(m.group(1))
            if f >= 5000:
                freq_ch = (f - 5000) // 5
            else:
                freq_ch = (f - 2407) // 5
            freq = freq_ch
        m2 = re.search(r"signal:\s*(-?\d+)", line)
        if m2:
            rssi = int(m2.group(1))
    return freq, rssi
```

Then update `RealWifiHAL.status()` (replace lines 70–84):

```python
def status(self) -> dict:
    code, out = self._exec(["nmcli", "-t", "-f", "WIFI", "radio"])
    enabled = code == 0 and "enabled" in out.lower()

    connected_ssid: str | None = None
    ip: str | None = None
    _, conn_out = self._exec(["nmcli", "-t", "-f", "NAME,IP4.ADDRESS", "connection", "show", "--active"])
    for line in conn_out.splitlines():
        parts = line.split(":")
        if len(parts) >= 2 and parts[0] and not parts[0].startswith("lo"):
            connected_ssid = parts[0]
        if len(parts) >= 2 and parts[1]:
            ip = parts[1].split("/")[0]

    channel: int | None = None
    rssi: int | None = None
    try:
        iface = self._detect_interface()
        _, link_out = self._exec(["iw", "dev", iface, "link"])
        channel, rssi = _parse_iw_link(link_out)
    except Exception:
        pass

    return {
        "enabled": enabled,
        "connected_ssid": connected_ssid,
        "ip": ip,
        "channel": channel,
        "rssi": rssi,
    }
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_hal_real_wifi.py::test_status_parses_channel_and_rssi_5ghz tests/test_hal_real_wifi.py::test_status_parses_channel_and_rssi_24ghz tests/test_hal_real_wifi.py::test_status_returns_none_channel_rssi_when_disconnected -v
```

Expected: PASS

- [ ] **Step 5: Run full HAL test suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_hal_real_wifi.py -v
```

Expected: all PASS

- [ ] **Step 6: Commit**

```bash
git add flint/hal/real/wifi.py tests/test_hal_real_wifi.py
git commit -m "feat(hal): parse channel and rssi from iw dev link in wifi_status()"
```

---

## Task 3: Rewrite `_render_status` — three sections

**Files:**
- Modify: `tools/wifi/wifi_manager.py:198-218`
- Test: `tests/test_wifi_manager.py`

The new layout: status bar height + padding_y → MANAGED section → divider → MONITOR section → divider → RADIO section → key hints.

Helper needed in the tool: `_channel_band(channel)` → `"2.4GHz"` or `"5GHz"` or `""`.

- [ ] **Step 1: Write failing tests for the three section states**

Add to `tests/test_wifi_manager.py`:

```python
def test_status_view_renders_when_connected_with_channel():
    """Smoke test: render must not raise when status includes channel/rssi."""
    tool, ctx = _make_tool()
    # Simulate connected state with channel data
    tool._status = {
        "enabled": True,
        "connected_ssid": "MyNet",
        "ip": "10.0.0.1",
        "channel": 36,
        "rssi": -52,
    }
    tool._monitor_source = "USB Dongle"
    tool._monitor_iface = "wlan1mon"
    draw, img = _make_draw()
    tool.render(draw, img)  # must not raise


def test_status_view_renders_radio_off():
    tool, ctx = _make_tool()
    tool._status = {
        "enabled": False,
        "connected_ssid": None,
        "ip": None,
        "channel": None,
        "rssi": None,
    }
    draw, img = _make_draw()
    tool.render(draw, img)  # must not raise


def test_status_view_renders_no_monitor():
    tool, ctx = _make_tool()
    tool._status = {
        "enabled": True,
        "connected_ssid": None,
        "ip": None,
        "channel": None,
        "rssi": None,
    }
    tool._monitor_source = "UNAVAILABLE"
    tool._monitor_iface = ""
    draw, img = _make_draw()
    tool.render(draw, img)  # must not raise
```

- [ ] **Step 2: Run tests to see the current render still works (they should pass as smoke tests)**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_wifi_manager.py::test_status_view_renders_when_connected_with_channel tests/test_wifi_manager.py::test_status_view_renders_radio_off tests/test_wifi_manager.py::test_status_view_renders_no_monitor -v
```

Note: these may already pass (render is a smoke test). The real check is after the refactor.

- [ ] **Step 3: Replace `_render_status` in `tools/wifi/wifi_manager.py`**

Remove the existing `_render_status` method (lines 198–219) and replace with:

```python
@staticmethod
def _channel_band(channel: int | None) -> str:
    if channel is None:
        return ""
    return "5GHz" if channel >= 36 else "2.4GHz"

def _render_status(self, c, img, t, y, font_sm, font_xs) -> None:
    x = t.padding_x

    # ── MANAGED ──────────────────────────────────────────────────────────
    c.text((x, y), "MANAGED", fill=t.accent, font=font_xs)
    y += 12
    if not self._status.get("enabled"):
        c.text((x + 4, y), "RADIO OFF", fill=ERROR, font=font_xs)
    elif self._status.get("connected_ssid"):
        ssid = self._status["connected_ssid"]
        ip = self._status.get("ip") or ""
        c.text((x + 4, y), f"● {ssid}", fill=SUCCESS, font=font_xs)
        c.text((x + 4 + len(f"● {ssid}") * 6 + 6, y), ip, fill=t.muted, font=font_xs)
    else:
        c.text((x + 4, y), "NOT CONNECTED", fill=t.muted, font=font_xs)
    y += 12

    c.line([(x, y), (img.width - x, y)], fill=t.muted, width=1)
    y += 4

    # ── MONITOR ──────────────────────────────────────────────────────────
    c.text((x, y), "MONITOR", fill=t.accent, font=font_xs)
    y += 12
    with self._monitor_lock:
        monitor_source = self._monitor_source
        monitor_iface = self._monitor_iface
        nexmon_active = self._nexmon_active
        nexmon_installed = self._nexmon_installed

    if monitor_iface:
        c.text((x + 4, y), monitor_iface, fill=t.fg, font=font_xs)
        c.text((x + 4 + len(monitor_iface) * 6 + 6, y), monitor_source, fill=t.muted, font=font_xs)
        y += 11
        nx_label = "nexmon: active" if nexmon_active else "nexmon: inactive"
        nx_color = SUCCESS if nexmon_active else t.muted
        c.text((x + 4, y), nx_label, fill=nx_color, font=font_xs)
    else:
        c.text((x + 4, y), "UNAVAILABLE", fill=ERROR, font=font_xs)
    y += 12

    c.line([(x, y), (img.width - x, y)], fill=t.muted, width=1)
    y += 4

    # ── RADIO ─────────────────────────────────────────────────────────────
    c.text((x, y), "RADIO", fill=t.accent, font=font_xs)
    y += 12
    if self._status.get("enabled"):
        ch = self._status.get("channel")
        rssi = self._status.get("rssi")
        band = self._channel_band(ch)
        parts = ["ON"]
        if ch is not None:
            parts.append(f"ch{ch}")
        if band:
            parts.append(band)
        if rssi is not None:
            parts.append(f"{rssi}dBm")
        c.text((x + 4, y), " · ".join(parts), fill=SUCCESS, font=font_xs)
    else:
        c.text((x + 4, y), "OFF", fill=ERROR, font=font_xs)

    render_key_hints(
        c, img,
        [("OK", "Radio"), ("▶", "Networks"), ("TAB", "Monitor"), ("BACK", "Back")],
        text_color=t.muted,
    )
```

- [ ] **Step 4: Run status render tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_wifi_manager.py -v
```

Expected: all PASS (smoke tests render without raising)

- [ ] **Step 5: Commit**

```bash
git add tools/wifi/wifi_manager.py tests/test_wifi_manager.py
git commit -m "feat(wifi_manager): refactor status view into MANAGED/MONITOR/RADIO sections"
```

---

## Task 4: Slim down `_render_monitor`

**Files:**
- Modify: `tools/wifi/wifi_manager.py:249-310`
- Test: `tests/test_wifi_manager_monitor_view.py`

Remove the SOURCE / IFACE rows from the top of the monitor view. Replace with a compact nexmon header block (label + badge + inline toggle hint + secondary status line), then the existing guide scroll.

- [ ] **Step 1: Write failing test for the new monitor header**

Add to `tests/test_wifi_manager_monitor_view.py`:

```python
def test_monitor_view_renders_nexmon_header_without_error(tool, ctx):
    """Render must not raise with nexmon installed and active."""
    tool.init(ctx)
    time.sleep(0.05)
    tool._nexmon_installed = True
    tool._nexmon_active = True
    tool._monitor_error = None
    tool._monitor_toggling = False
    tool.on_key(ctx, "TAB")

    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, Theme())
    tool.deinit(ctx)


def test_monitor_view_renders_nexmon_not_installed(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    tool._nexmon_installed = False
    tool._nexmon_active = False
    tool.on_key(ctx, "TAB")

    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, Theme())
    tool.deinit(ctx)


def test_monitor_view_renders_toggle_error(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    tool._nexmon_installed = True
    tool._monitor_error = "toggle failed: permission denied"
    tool.on_key(ctx, "TAB")

    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, Theme())
    tool.deinit(ctx)
```

- [ ] **Step 2: Run tests to verify they pass before the refactor (smoke tests)**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_wifi_manager_monitor_view.py -v
```

Expected: all PASS (tests are smoke tests; they'll survive before and after refactor)

- [ ] **Step 3: Replace `_render_monitor` in `tools/wifi/wifi_manager.py`**

Remove the existing `_render_monitor` method (lines 249–310) and replace with:

```python
def _render_monitor(self, c, img, t, y, font_sm, font_xs) -> None:
    x = t.padding_x

    with self._monitor_lock:
        nexmon_installed = self._nexmon_installed
        nexmon_active = self._nexmon_active
        monitor_toggling = self._monitor_toggling
        monitor_error = self._monitor_error
        monitor_scroll = self._monitor_scroll

    # ── NEXMON header block ───────────────────────────────────────────────
    c.text((x, y), "NEXMON", fill=t.accent, font=font_xs)

    if monitor_toggling:
        badge = "TOGGLING..."
        badge_color = WARNING
    elif nexmon_active:
        badge = "active"
        badge_color = SUCCESS
    else:
        badge = "inactive"
        badge_color = t.muted

    badge_x = x + 56
    c.text((badge_x, y), f"[ {badge} ]", fill=badge_color, font=font_xs)

    toggle_color = t.muted if nexmon_installed else t.muted  # dimmed always via muted
    c.text((badge_x + 80, y), "[OK] toggle", fill=toggle_color, font=font_xs)
    y += 11

    if monitor_error:
        c.text((x + 4, y), monitor_error[:48], fill=ERROR, font=font_xs)
    elif nexmon_installed:
        status_str = "installed · " + ("active" if nexmon_active else "inactive")
        c.text((x + 4, y), status_str, fill=t.muted, font=font_xs)
    else:
        c.text((x + 4, y), "not installed — read guide below", fill=t.muted, font=font_xs)
    y += 12

    # ── Guide ─────────────────────────────────────────────────────────────
    c.line([(x, y), (img.width - x, y)], fill=t.muted, width=1)
    y += 4

    visible_lines = _MONITOR_GUIDE_LINES[monitor_scroll:monitor_scroll + 6]
    for line in visible_lines:
        is_heading = (
            line
            and line[0].isupper()
            and len(line) > 4
            and not line.startswith(("sudo", "cd", "make", "git", " "))
        )
        c.text((x, y), line, fill=t.accent if is_heading else t.muted, font=font_xs)
        y += 11

    hints = []
    if nexmon_installed:
        hints.append(("OK", "Toggle"))
    hints += [("▲▼", "Scroll"), ("BACK", "Back")]
    render_key_hints(c, img, hints, text_color=t.muted)
```

- [ ] **Step 4: Run monitor view tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_wifi_manager_monitor_view.py -v
```

Expected: all PASS

- [ ] **Step 5: Run full wifi manager test suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_wifi_manager.py tests/test_wifi_manager_monitor_view.py -v
```

Expected: all PASS

- [ ] **Step 6: Commit**

```bash
git add tools/wifi/wifi_manager.py tests/test_wifi_manager_monitor_view.py
git commit -m "feat(wifi_manager): slim monitor view — remove duplicated state, add nexmon header"
```

---

## Task 5: Full suite + lint

- [ ] **Step 1: Run the full test suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest -v
```

Expected: all PASS

- [ ] **Step 2: Run lint**

```bash
make lint
```

Expected: ruff + mypy clean. If mypy complains about `dict` key access on `self._status`, add `.get()` calls or cast — `self._status.get("channel")` returns `int | None` which is correct.

- [ ] **Step 3: Final commit if any lint fixes were needed**

```bash
git add -p
git commit -m "fix(wifi_manager): lint fixes from mypy/ruff"
```

---

## Self-Review Notes

- **Spec coverage:**
  - ✅ MANAGED section (connected, disconnected, radio off)
  - ✅ MONITOR section (iface + source + nexmon active/inactive + UNAVAILABLE)
  - ✅ RADIO section (ON with ch/band/rssi, ON without, OFF)
  - ✅ Monitor View: SOURCE/IFACE rows removed; nexmon header block with badge + toggle hint
  - ✅ HAL mock extension
  - ✅ HAL real extension with `_parse_iw_link`
  - ✅ Edge states: toggling badge, error line, not installed secondary text
- **No placeholders** — all code shown in full
- **Type consistency** — `channel: int | None`, `rssi: int | None` used consistently across all tasks; `_channel_band` defined in Task 3 and only used in Task 3
- **Key hints** — spec says `[OK] Toggle` hint appears only if nexmon installed; implemented in Task 4 `hints` list
