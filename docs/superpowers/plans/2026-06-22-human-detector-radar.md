# Human Detector — PPI Radar Mode Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a PPI radar visualization mode to `HumanDetector`, toggled via TAB, while keeping the existing simple view unchanged.

**Architecture:** Two `Canvas` painter methods (`_render_simple`, `_render_radar`) live inside `HumanDetector`. TAB sets `self._mode`. Two new dataclasses (`Blip`, `Ripple`) are added at module level. `_on_beacon` upserts blips; `_tick_loop` expires stale ones. `HumanDetectorEngine` is untouched.

**Tech Stack:** Python 3.13, Pillow via `pixie.widgets.Canvas`, `math.tau`, `time.monotonic()`. No new dependencies.

---

## File map

| File | Change |
|---|---|
| `tools/wifi/human_detector.py` | Add `Blip`, `Ripple` dataclasses; `_mode`, `_blips`, `_ripples`, `_last_blip_bearing` fields; TAB handler; blip upsert in `_on_beacon`; blip expiry in `_tick_loop`; `_render_simple` / `_render_radar` split; 5 radar painter methods |
| `tests/test_human_detector.py` | 8 new tests (blip mapping, lifecycle, TAB, radar render) |

---

## Task 1: Blip + Ripple dataclasses and angle/radius helpers

**Files:**
- Modify: `tools/wifi/human_detector.py`
- Test: `tests/test_human_detector.py`

- [ ] **Step 1.1 — Write failing tests**

Add to `tests/test_human_detector.py`:

```python
import math

_TAU = math.tau


def test_blip_angle_stable_for_bssid():
    """Same BSSID always produces the same angle."""
    from tools.wifi.human_detector import _blip_angle
    a1 = _blip_angle("AA:BB:CC:DD:EE:01")
    a2 = _blip_angle("AA:BB:CC:DD:EE:01")
    assert a1 == a2
    assert 0.0 <= a1 < _TAU


def test_blip_angle_differs_per_bssid():
    """Different BSSIDs produce different angles (for our fixture set)."""
    from tools.wifi.human_detector import _blip_angle
    assert _blip_angle("AA:BB:CC:DD:EE:01") != _blip_angle("AA:BB:CC:DD:EE:02")


def test_blip_radius_strong_rssi():
    """Strong RSSI (-45 dBm) maps to radius <= 0.36 * R."""
    from tools.wifi.human_detector import _blip_radius
    R = 58
    r = _blip_radius(-45.0, R)
    assert r <= 0.36 * R, f"Expected radius <= {0.36*R:.1f}, got {r:.1f}"


def test_blip_radius_weak_rssi():
    """Weak RSSI (-90 dBm) maps to radius >= 0.85 * R."""
    from tools.wifi.human_detector import _blip_radius
    R = 58
    r = _blip_radius(-90.0, R)
    assert r >= 0.85 * R, f"Expected radius >= {0.85*R:.1f}, got {r:.1f}"


def test_blip_radius_clamps():
    """Extreme RSSI values stay within [0.30R, 0.90R]."""
    from tools.wifi.human_detector import _blip_radius
    R = 58
    assert _blip_radius(-10.0, R) == pytest.approx(0.30 * R)
    assert _blip_radius(-120.0, R) == pytest.approx(0.90 * R)
```

- [ ] **Step 1.2 — Run tests to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_human_detector.py::test_blip_angle_stable_for_bssid tests/test_human_detector.py::test_blip_radius_strong_rssi -v
```

Expected: `ImportError: cannot import name '_blip_angle'`

- [ ] **Step 1.3 — Add dataclasses and helper functions**

Add immediately after the `_CALIBRATE_SECS` constant in `tools/wifi/human_detector.py`:

```python
import math
from dataclasses import dataclass, field

_TAU = math.tau
_RADAR_R = 58            # px — radar circle radius
_RADAR_CX = 160          # px — center x (screen center)
_RADAR_CY = 83           # px — center y (midpoint of content area)
_BLIP_MAX = 12           # max simultaneous blips
_BLIP_TTL = 15.0         # seconds before a blip expires
_RIPPLE_DURATION = 0.6   # seconds per ripple lifetime
_RIPPLE_MAX_R = 12       # px — max ripple radius
_SWEEP_PERIOD = 6.0      # seconds per full rotation
_SWEEP_TRAIL = 22        # steps in phosphor trail


@dataclass
class Blip:
    bssid: str
    angle: float       # radians, stable hash of BSSID
    radius: float      # px within radar circle
    rssi: float        # latest dBm
    born: float        # time.monotonic() at creation
    last_seen: float   # updated on every beacon


@dataclass
class Ripple:
    cx: int            # pixel center x of parent blip
    cy: int            # pixel center y of parent blip
    born: float        # time.monotonic() at spawn


def _blip_angle(bssid: str) -> float:
    """Stable angle in [0, TAU) for a given BSSID."""
    return (int(bssid.replace(":", ""), 16) % 1000) / 1000 * _TAU


def _blip_radius(rssi: float, R: float) -> float:
    """Map RSSI (dBm) to radius in px. Strong (-45) → close, weak (-90) → far."""
    t = max(0.0, min(1.0, (rssi + 45.0) / -45.0))
    return R * (0.30 + t * 0.60)
```

- [ ] **Step 1.4 — Run tests to verify they pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_human_detector.py::test_blip_angle_stable_for_bssid tests/test_human_detector.py::test_blip_angle_differs_per_bssid tests/test_human_detector.py::test_blip_radius_strong_rssi tests/test_human_detector.py::test_blip_radius_weak_rssi tests/test_human_detector.py::test_blip_radius_clamps -v
```

Expected: 5 PASS

- [ ] **Step 1.5 — Commit**

```bash
git add tools/wifi/human_detector.py tests/test_human_detector.py
git commit -m "feat(human-detector): add Blip/Ripple dataclasses and angle/radius helpers"
```

---

## Task 2: Blip lifecycle — upsert in `_on_beacon`, expiry in `_tick_loop`

**Files:**
- Modify: `tools/wifi/human_detector.py`
- Test: `tests/test_human_detector.py`

- [ ] **Step 2.1 — Write failing tests**

Add to `tests/test_human_detector.py`:

```python
def test_blip_created_on_beacon(tool, ctx):
    """_on_beacon must create a Blip for a new BSSID."""
    tool.init(ctx)
    tool._on_beacon({"bssid": "AA:BB:CC:DD:EE:01", "rssi": -60})
    assert "AA:BB:CC:DD:EE:01" in tool._blips
    tool.deinit(ctx)


def test_blip_updated_on_repeat_beacon(tool, ctx):
    """_on_beacon must update rssi and last_seen for an existing BSSID."""
    tool.init(ctx)
    tool._on_beacon({"bssid": "AA:BB:CC:DD:EE:01", "rssi": -60})
    born = tool._blips["AA:BB:CC:DD:EE:01"].born
    tool._on_beacon({"bssid": "AA:BB:CC:DD:EE:01", "rssi": -55})
    b = tool._blips["AA:BB:CC:DD:EE:01"]
    assert b.rssi == pytest.approx(-55.0)
    assert b.born == pytest.approx(born)   # born must not change on update
    tool.deinit(ctx)


def test_blip_cap_at_12(tool, ctx):
    """More than 12 unique BSSIDs: oldest is evicted."""
    tool.init(ctx)
    for i in range(13):
        tool._on_beacon({"bssid": f"AA:BB:CC:DD:EE:{i:02X}", "rssi": -60})
    assert len(tool._blips) == 12
    tool.deinit(ctx)


def test_blip_expires_after_ttl(tool, ctx):
    """Blips not seen for >15 s must be removed by _expire_blips."""
    from tools.wifi.human_detector import _BLIP_TTL
    tool.init(ctx)
    tool._on_beacon({"bssid": "AA:BB:CC:DD:EE:01", "rssi": -60})
    # backdate last_seen beyond TTL
    tool._blips["AA:BB:CC:DD:EE:01"].last_seen = time.monotonic() - _BLIP_TTL - 1.0
    tool._expire_blips()
    assert "AA:BB:CC:DD:EE:01" not in tool._blips
    tool.deinit(ctx)
```

- [ ] **Step 2.2 — Run tests to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_human_detector.py::test_blip_created_on_beacon tests/test_human_detector.py::test_blip_expires_after_ttl -v
```

Expected: `AttributeError: 'HumanDetector' object has no attribute '_blips'`

- [ ] **Step 2.3 — Add `_blips`, `_ripples`, `_last_blip_bearing` to `__init__`**

In `HumanDetector.__init__`, add after `self._error: str | None = None`:

```python
        self._mode: str = "simple"
        self._blips: dict[str, Blip] = {}
        self._ripples: list[Ripple] = []
        self._last_blip_bearing: float | None = None
```

Also reset them in `init()` after `self._error = None`:

```python
        self._blips = {}
        self._ripples = []
        self._last_blip_bearing = None
```

- [ ] **Step 2.4 — Update `_on_beacon` to upsert blips**

Replace the existing `_on_beacon` method:

```python
    def _on_beacon(self, beacon: dict) -> None:
        rssi = float(beacon.get("rssi", -80))
        bssid = beacon.get("bssid", "")
        self._engine.push_rssi(rssi, bssid)
        if not bssid:
            return
        now = time.monotonic()
        if bssid in self._blips:
            self._blips[bssid].rssi = rssi
            self._blips[bssid].last_seen = now
        else:
            angle = _blip_angle(bssid)
            self._blips[bssid] = Blip(
                bssid=bssid,
                angle=angle,
                radius=_blip_radius(rssi, _RADAR_R),
                rssi=rssi,
                born=now,
                last_seen=now,
            )
            self._last_blip_bearing = math.degrees(angle) % 360
            # evict oldest if over cap
            if len(self._blips) > _BLIP_MAX:
                oldest = min(self._blips, key=lambda k: self._blips[k].last_seen)
                del self._blips[oldest]
```

- [ ] **Step 2.5 — Add `_expire_blips` and call it from `_tick_loop`**

Add after `_on_beacon`:

```python
    def _expire_blips(self) -> None:
        now = time.monotonic()
        self._blips = {k: v for k, v in self._blips.items()
                       if now - v.last_seen < _BLIP_TTL}
```

In `_tick_loop`, after `self._engine.tick()`:

```python
            self._expire_blips()
```

- [ ] **Step 2.6 — Run tests to verify they pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_human_detector.py::test_blip_created_on_beacon tests/test_human_detector.py::test_blip_updated_on_repeat_beacon tests/test_human_detector.py::test_blip_cap_at_12 tests/test_human_detector.py::test_blip_expires_after_ttl -v
```

Expected: 4 PASS

- [ ] **Step 2.7 — Run full suite to check no regressions**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_human_detector.py -v
```

Expected: all PASS

- [ ] **Step 2.8 — Commit**

```bash
git add tools/wifi/human_detector.py tests/test_human_detector.py
git commit -m "feat(human-detector): blip upsert in _on_beacon, expiry in _tick_loop"
```

---

## Task 3: TAB key toggles mode

**Files:**
- Modify: `tools/wifi/human_detector.py`
- Test: `tests/test_human_detector.py`

- [ ] **Step 3.1 — Write failing test**

Add to `tests/test_human_detector.py`:

```python
def test_tab_toggles_mode(tool, ctx):
    """TAB must cycle simple → radar → simple."""
    tool.init(ctx)
    assert tool._mode == "simple"
    tool.on_key(ctx, "TAB")
    assert tool._mode == "radar"
    tool.on_key(ctx, "TAB")
    assert tool._mode == "simple"
    tool.deinit(ctx)
```

- [ ] **Step 3.2 — Run test to verify it fails**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_human_detector.py::test_tab_toggles_mode -v
```

Expected: FAIL — TAB not handled, mode stays `"simple"`

- [ ] **Step 3.3 — Add TAB handler to `on_key`**

In `on_key`, add after the `elif key == "BACK":` block:

```python
        elif key == "TAB":
            self._mode = "radar" if self._mode == "simple" else "simple"
```

- [ ] **Step 3.4 — Run test to verify it passes**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_human_detector.py::test_tab_toggles_mode -v
```

Expected: PASS

- [ ] **Step 3.5 — Commit**

```bash
git add tools/wifi/human_detector.py tests/test_human_detector.py
git commit -m "feat(human-detector): TAB toggles simple/radar mode"
```

---

## Task 4: Split render() into `_render_simple` / `_render_radar` dispatch

**Files:**
- Modify: `tools/wifi/human_detector.py`
- Test: `tests/test_human_detector.py`

- [ ] **Step 4.1 — Write failing test**

Add to `tests/test_human_detector.py`:

```python
def test_render_radar_does_not_raise(tool, ctx):
    """render() in radar mode must complete without raising."""
    tool.init(ctx)
    tool._mode = "radar"
    time.sleep(0.15)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)   # must not raise
    tool.deinit(ctx)
```

- [ ] **Step 4.2 — Run test to verify it fails**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_human_detector.py::test_render_radar_does_not_raise -v
```

Expected: FAIL — `render()` ignores `_mode`, draws simple view (won't raise, but test structure forces us to add the dispatch first)

Actually the test will PASS at this point because simple render doesn't raise. That's fine — we need this test to catch regressions later. Proceed.

- [ ] **Step 4.3 — Refactor `render()` into dispatch + `_render_simple`**

Replace the entire `render` method with:

```python
    def render(self, c: Any, img: Any, theme: Any = None) -> None:
        _t = theme or Theme()
        w, h = img.width, img.height

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)

        snap = self._engine.snapshot()
        ap_label = f"AP:{snap['ap_count']}"
        draw_tool_header(c, img, "HUMAN DETECTOR", status_text=ap_label)

        if self._error:
            font_sm = _default_font(_t.font_size_sm)
            y = _HEADER_H + _PAD_Y
            c.text((_PAD_X, y + 10), self._error, font=font_sm, fill=ERROR)
            render_key_hints(c, img, self._key_hints(), text_color=_t.muted)
            return

        if self._mode == "radar":
            self._render_radar(c, img, snap, _t)
        else:
            self._render_simple(c, img, snap, _t)

    def _key_hints(self) -> list[tuple[str, str]]:
        tab_label = "Simple" if self._mode == "radar" else "Radar"
        return [("OK", "Calibrate"), ("TAB", tab_label), ("BACK", "Exit")]

    def _render_simple(self, c: Any, img: Any, snap: dict, _t: Any) -> None:
        w, h = img.width, img.height
        font_sm = _default_font(_t.font_size_sm)
        font_xs = _default_font(_t.font_size_xs)

        y = _HEADER_H + _PAD_Y

        # ── Motion bar ────────────────────────────────────────────────────
        bar_h = 10
        bar_max_w = w - _PAD_X * 2 - 36

        def _paint_bar(draw: Any, bimg: Any, rect: tuple) -> None:
            _, _, bw, _ = rect
            fill_w = max(1, round(snap["motion_now"] * bw))
            bar_color = ERROR if snap["presence"] else WARNING
            draw.rectangle([(0, 0), (bw, bar_h)], fill=_t.status_bg)
            draw.rectangle([(0, 0), (fill_w, bar_h)], fill=bar_color)

        Canvas(painter=_paint_bar).render(c, img, (_PAD_X, y + 2, bar_max_w, bar_h))
        val_label = f"{snap['motion_now']:.2f}"
        c.text((_PAD_X + bar_max_w + 4, y + 2), val_label, font=font_xs, fill=_t.fg)

        y += bar_h + _PAD_Y + 2

        # ── Presence badge + threshold ─────────────────────────────────────
        badge_variant = "error" if snap["presence"] else "success"
        if self._calibrating:
            c.text((_PAD_X, y), "CALIBRATING...", font=font_sm, fill=WARNING)
        else:
            badge_label = "PRESENCE" if snap["presence"] else "CLEAR"
            draw_badge(img, (_PAD_X, y, _PAD_X + 68, y + 12), badge_label, draw=c, variant=badge_variant)

        thr_label = f"THR:{snap['threshold']:.2f} ▲▼"
        thr_w = font_xs.getlength(thr_label) if hasattr(font_xs, "getlength") else 60
        c.text((w - int(thr_w) - _PAD_X, y), thr_label, font=font_xs, fill=_t.muted)

        y += 14 + _PAD_Y

        # ── LineChart ──────────────────────────────────────────────────────
        chart_bottom = h - HINT_H - _PAD_Y
        chart_h = chart_bottom - y
        history = snap["history"]
        if chart_h > 20:
            chart = LineChart(samples=history, label="motion")
            chart.render(c, img, (_PAD_X, y, w - _PAD_X * 2, chart_h))

            if len(history) >= 2:
                axis_label_w = 24
                plot_x = _PAD_X + axis_label_w
                plot_w = w - _PAD_X * 2 - axis_label_w - 4
                thr_y = y + 4 + round((1.0 - snap["threshold"]) * (chart_h - 16))

                def _paint_thr_line(draw: Any, bimg: Any, rect: tuple) -> None:
                    _, _, lw, _ = rect
                    draw.line([(0, 0), (lw, 0)], fill=_t.muted, width=1)

                Canvas(painter=_paint_thr_line).render(c, img, (plot_x, thr_y, plot_w, 1))

        render_key_hints(c, img, self._key_hints(), text_color=_t.muted)

    def _render_radar(self, c: Any, img: Any, snap: dict, _t: Any) -> None:
        # Placeholder — implemented in Task 5
        render_key_hints(c, img, self._key_hints(), text_color=_t.muted)
```

Also update `help_text`:

```python
    help_text = """\
Human Detector uses Wi-Fi beacon RSSI variance to detect motion.

TAB: Toggle between simple view and radar view

Simple view:
- Bar: current motion level (red = above threshold)
- PRESENCE/CLEAR: detection state
- Graph: 60-second motion history

Radar view:
- Sweep arm: rotates every 6 s, brighter when motion detected
- Blips: each AP as a contact (strong = close, weak = far)
- Ripples: ping effect when sweep crosses a contact

OK: Calibrate (reset baseline)
F2/F3: Raise/lower detection threshold
BACK: Exit
"""
```

- [ ] **Step 4.4 — Run full suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_human_detector.py -v
```

Expected: all PASS (simple view unchanged; radar renders empty but doesn't raise)

- [ ] **Step 4.5 — Commit**

```bash
git add tools/wifi/human_detector.py tests/test_human_detector.py
git commit -m "feat(human-detector): dispatch render to simple/radar, stub radar view"
```

---

## Task 5: Radar painter — grid, sweep arm, blips, ripples, status bar

**Files:**
- Modify: `tools/wifi/human_detector.py`
- Test: `tests/test_human_detector.py`

- [ ] **Step 5.1 — Write failing pixel-content test**

Add to `tests/test_human_detector.py`:

```python
def test_render_radar_has_content(tool, ctx):
    """Radar mode must draw visible content in the radar area (not blank)."""
    tool.init(ctx)
    tool._mode = "radar"
    # inject a beacon so there's at least one blip
    tool._on_beacon({"bssid": "AA:BB:CC:DD:EE:01", "rssi": -60})
    time.sleep(0.15)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)
    # The radar circle center is at (160, 83); sample a ring of pixels
    cx, cy, R = 160, 83, 58
    ring_pixels = [
        img.getpixel((int(cx + R * 0.5 * math.cos(a)), int(cy + R * 0.5 * math.sin(a))))
        for a in [i * _TAU / 8 for i in range(8)]
    ]
    assert any(sum(p) > 40 for p in ring_pixels), "Radar grid must be visible"
```

Also add at the top of the test file (after existing imports):
```python
import math
_TAU = math.tau
```

- [ ] **Step 5.2 — Run test to verify it fails**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_human_detector.py::test_render_radar_has_content -v
```

Expected: FAIL — radar area is blank (placeholder stub renders nothing in that region)

- [ ] **Step 5.3 — Implement `_render_radar` and painter helpers**

Replace the `_render_radar` stub with the full implementation. Add the following methods to `HumanDetector`:

```python
    def _render_radar(self, c: Any, img: Any, snap: dict, _t: Any) -> None:
        h = img.height
        content_h = h - HINT_H - _PAD_Y - _HEADER_H
        content_y = _HEADER_H

        def _paint(draw: Any, bimg: Any, rect: tuple) -> None:
            rx, ry, rw, rh = rect
            cx = rw // 2
            cy = rh // 2 - 8   # shift up slightly to leave room for status bar
            R = _RADAR_R
            now = time.monotonic()
            sweep = (now % _SWEEP_PERIOD) / _SWEEP_PERIOD * _TAU

            self._draw_grid(draw, cx, cy, R, _t)
            self._spawn_ripples(cx, cy, R, sweep, now)
            self._draw_ripples(draw, now, _t)
            self._draw_blips(draw, cx, cy, R, now, _t)
            self._draw_sweep(draw, cx, cy, R, sweep, snap["motion_now"], _t)
            self._draw_radar_status(draw, bimg, snap, _t)

        Canvas(painter=_paint).render(c, img, (0, content_y, img.width, content_h))
        render_key_hints(c, img, self._key_hints(), text_color=_t.muted)

    def _draw_grid(self, draw: Any, cx: int, cy: int, R: int, _t: Any) -> None:
        for frac in (0.33, 0.66, 1.00):
            r = int(R * frac)
            draw.ellipse([(cx - r, cy - r), (cx + r, cy + r)], outline=_t.muted)
        # Cardinal labels
        font = _default_font(_t.font_size_xs)
        for label, dx, dy in [("N", 0, -1), ("S", 0, 1), ("E", 1, 0), ("W", -1, 0)]:
            lx = cx + int(dx * (R + 4)) - 2
            ly = cy + int(dy * (R + 4)) - 4
            draw.text((lx, ly), label, font=font, fill=_t.muted)

    def _spawn_ripples(self, cx: int, cy: int, R: int, sweep: float, now: float) -> None:
        """Spawn a ripple when the sweep arm crosses a blip (within ±0.15 rad)."""
        for blip in list(self._blips.values()):
            diff = (sweep - blip.angle) % _TAU
            if diff < 0.15 or diff > _TAU - 0.15:
                bx = cx + int(math.cos(blip.angle) * blip.radius)
                by = cy + int(math.sin(blip.angle) * blip.radius)
                # Avoid duplicate ripples within the same sweep pass
                if not any(abs(r.cx - bx) < 4 and abs(r.cy - by) < 4
                           and now - r.born < 0.3 for r in self._ripples):
                    self._ripples.append(Ripple(cx=bx, cy=by, born=now))
        # Remove expired ripples
        self._ripples = [r for r in self._ripples if now - r.born < _RIPPLE_DURATION]

    def _draw_ripples(self, draw: Any, now: float, _t: Any) -> None:
        from pixie.tokens import CYAN_500
        for ripple in self._ripples:
            age = (now - ripple.born) / _RIPPLE_DURATION   # 0.0 → 1.0
            r = int(age * _RIPPLE_MAX_R)
            if r < 1:
                continue
            alpha = int((1.0 - age) * 200)
            color = (CYAN_500[0], CYAN_500[1], CYAN_500[2])
            draw.ellipse(
                [(ripple.cx - r, ripple.cy - r), (ripple.cx + r, ripple.cy + r)],
                outline=color,
            )

    def _draw_blips(self, draw: Any, cx: int, cy: int, R: int, now: float, _t: Any) -> None:
        from pixie.tokens import SUCCESS
        for blip in self._blips.values():
            bx = cx + int(math.cos(blip.angle) * blip.radius)
            by = cy + int(math.sin(blip.angle) * blip.radius)
            age = now - blip.last_seen
            color = _t.muted if age > 10.0 else SUCCESS
            draw.ellipse([(bx - 2, by - 2), (bx + 2, by + 2)], fill=color)

    def _draw_sweep(self, draw: Any, cx: int, cy: int, R: int,
                    sweep: float, motion: float, _t: Any) -> None:
        from pixie.tokens import CYAN_500
        # Trail: 22 steps behind the arm head
        for i in range(_SWEEP_TRAIL):
            frac = i / _SWEEP_TRAIL            # 0 = head, 1 = tail
            a = sweep - frac * 0.6             # trail spans ~34 degrees
            tr = int(R * (1.0 - frac * 0.1))  # slight radius taper
            ex = cx + int(math.cos(a) * tr)
            ey = cy + int(math.sin(a) * tr)
            # Blend from CYAN_500 (head) toward muted (tail), scaled by motion
            bright = max(0.0, 1.0 - frac) * (0.3 + 0.7 * motion)
            cr = int(_t.muted[0] + (CYAN_500[0] - _t.muted[0]) * bright)
            cg = int(_t.muted[1] + (CYAN_500[1] - _t.muted[1]) * bright)
            cb = int(_t.muted[2] + (CYAN_500[2] - _t.muted[2]) * bright)
            draw.line([(cx, cy), (ex, ey)], fill=(cr, cg, cb), width=1)

    def _draw_radar_status(self, draw: Any, img: Any, snap: dict, _t: Any) -> None:
        from pixie.tokens import SUCCESS
        font = _default_font(_t.font_size_xs)
        h = img.height if hasattr(img, "height") else 100
        # Use local coords (Canvas painter); status bar at bottom of rect
        sy = h - HINT_H - 14   # 14px above key hints area

        # Left: CONTACT / SCANNING (blink 500ms)
        if snap["presence"]:
            blink_on = int(time.monotonic() * 2) % 2 == 0
            left = ">>CONTACT<<" if blink_on else ""
            left_color = ERROR
        else:
            left = "SCANNING.."
            left_color = SUCCESS
        draw.text((_PAD_X, sy), left, font=font, fill=left_color)

        # Center: BRG
        if self._last_blip_bearing is not None:
            center = f"BRG:{int(self._last_blip_bearing):03d}"
        else:
            center = f"T:{int(snap['threshold'] * 100):02d}%"
        w = img.width if hasattr(img, "width") else 320
        try:
            cw = int(font.getlength(center))
        except Exception:
            cw = len(center) * 5
        draw.text(((w - cw) // 2, sy), center, font=font, fill=_t.muted)

        # Right: AP count, motion%, dBm
        if self._blips:
            best_rssi = max(b.rssi for b in self._blips.values())
            right = f"AP:{snap['ap_count']} M:{int(snap['motion_now']*100)}% {int(best_rssi)}dBm"
        else:
            right = f"AP:{snap['ap_count']} M:{int(snap['motion_now']*100)}%"
        try:
            rw = int(font.getlength(right))
        except Exception:
            rw = len(right) * 5
        draw.text((w - rw - _PAD_X, sy), right, font=font, fill=_t.muted)
```

- [ ] **Step 5.4 — Run failing test**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_human_detector.py::test_render_radar_has_content -v
```

Expected: PASS

- [ ] **Step 5.5 — Run full suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_human_detector.py -v
```

Expected: all PASS

- [ ] **Step 5.6 — Run lint**

```bash
make lint
```

Fix any issues. The only pre-existing failure is `tools/scripts/capture_reel_handson.py:242` — ignore it.

- [ ] **Step 5.7 — Commit**

```bash
git add tools/wifi/human_detector.py tests/test_human_detector.py
git commit -m "feat(human-detector): PPI radar view with sweep arm, blips, ripples, status bar"
```

---

## Task 6: Final verification

- [ ] **Step 6.1 — Full test suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_human_detector.py -v
```

Expected: all PASS (35+ tests)

- [ ] **Step 6.2 — Lint**

```bash
make lint
```

Expected: 0 errors in files touched by this plan.

- [ ] **Step 6.3 — Smoke test in emulator**

```bash
make run
```

Navigate to WiFi → Human Detector. Verify:
- Simple view renders correctly (motion bar, badge, chart)
- TAB switches to radar view (grid rings, sweep arm rotating, N/S/E/W labels)
- TAB switches back to simple view
- OK triggers calibration in both modes
- F2/F3 adjust threshold in both modes
- BACK exits from both modes
- Key hint bar updates label ("Radar" / "Simple") on TAB

- [ ] **Step 6.4 — Final commit**

```bash
git add tools/wifi/human_detector.py tests/test_human_detector.py
git commit -m "feat(human-detector): PPI radar mode complete — sweep arm, blips, TAB toggle

Adds radar PPI visualization to HumanDetector:
- TAB toggles simple ↔ radar view
- Sweep arm rotates every 6 s, intensity driven by motion_now
- Blips per AP: BSSID → stable angle, RSSI → radius
- Ripples spawn when sweep crosses an active blip
- Radar status bar: CONTACT/SCANNING, BRG, AP count, motion %, dBm
- Blip lifecycle: 15 s TTL, max 12 simultaneous, evict oldest

Closes #199 prerequisite (raycaster deferred)

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com>"
```
