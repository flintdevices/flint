# Human Detector — PPI Radar Mode

**Date:** 2026-06-22
**Status:** Approved
**Scope:** Add a PPI radar visualization mode to the existing `HumanDetector` tool, alternated via TAB with the current simple view. No new tool, no new HAL functions, no new pixie widgets.

---

## 1. Overview

The `HumanDetector` tool gains a second rendering mode: a Plan Position Indicator (PPI) radar scope inspired by the ESP32 Cardputer-CSI-Human-Detector project. TAB toggles between the existing "simple" view (motion bar + badge + line chart) and the new "radar" view (sweep arm, blips, ripples).

Both modes share the same `HumanDetectorEngine` and the same sniff/tick worker threads. No engine changes are required.

Reference project: `~/git/Cardputer-CSI-Human-Detector`

---

## 2. Architecture

```
HumanDetector
├── _engine: HumanDetectorEngine        (unchanged)
├── _mode: Literal["simple", "radar"]   (new — TAB toggles)
├── _blips: dict[str, Blip]             (new — keyed by BSSID)
├── _ripples: list[Ripple]              (new)
├── _last_blip_bearing: float | None    (new — for status bar BRG field)
└── render()
    ├── mode == "simple" → _render_simple()   (existing code, unchanged)
    └── mode == "radar"  → Canvas(painter=_render_radar)
                           ├── _draw_grid()
                           ├── _draw_sweep()
                           ├── _draw_blips()
                           ├── _draw_ripples()
                           └── _draw_radar_status()
```

### 2.1 New dataclasses (module-level, not exported)

```python
@dataclass
class Blip:
    bssid: str
    angle: float       # radians, stable hash of BSSID
    radius: float      # 0.30–0.90 × R, mapped from RSSI
    rssi: float        # latest RSSI reading
    born: float        # time.monotonic() at creation
    last_seen: float   # updated on every beacon

@dataclass
class Ripple:
    cx: int            # pixel center x of parent blip
    cy: int            # pixel center y of parent blip
    born: float        # time.monotonic() at spawn
```

---

## 3. Data Mapping

### 3.1 Blip positioning

**Angle** — deterministic, stable per BSSID:
```python
angle = (int(bssid.replace(":", ""), 16) % 1000) / 1000 * TAU
```

**Radius** — mapped from RSSI (strong = close to center, weak = near edge):
```python
t = clamp((rssi + 45) / -45, 0.0, 1.0)   # -45 dBm → 0.0, -90 dBm → 1.0
radius = R * (0.30 + t * 0.60)            # 0.30R – 0.90R
```

### 3.2 Blip lifecycle

- `_on_beacon()` creates a new `Blip` on first sight of a BSSID, or updates `rssi` and `last_seen` on repeat.
- Maximum 12 simultaneous blips (oldest evicted when cap exceeded).
- Blip expires 15 s after `last_seen`. Cleanup runs inside `_tick_loop()` after `engine.tick()`.
- Blip pixel position: `(cx + cos(angle) * radius, cy + sin(angle) * radius)`.

### 3.3 Sweep arm

```python
sweep_angle = (time.monotonic() % 6.0) / 6.0 * TAU   # 6 s per full rotation
```

Trail: 22 steps behind the head, interpolating from `CYAN_500` (head) to `_t.muted` (tail). Trail brightness scaled by `engine.motion_now` — at `motion_now == 0` the trail is `_t.muted`; at `motion_now == 1` it is full `CYAN_500`.

### 3.4 Ripple generation

A ripple spawns when the sweep arm angle passes within ±0.15 rad of an active blip's angle. Each ripple:
- Starts at the blip's pixel position.
- Radius grows from 0 to 12 px over 600 ms, then is removed.
- Color: `CYAN_500` fading linearly to transparent over its lifetime.

Ripple check runs per-frame in `_draw_sweep()` — no background thread involvement.

### 3.5 Radar status bar

Rendered inside the radar `Canvas`, not via `render_key_hints`. Positioned at the bottom of the canvas area (y = 144–157):

| Position | Content |
|---|---|
| Left | `>>CONTACT<<` blinking (500 ms) if `presence`, else `SCANNING..` |
| Center | `BRG:XXX` (integer degrees of last spawned blip) or `T:XX%` if no blip yet |
| Right | `AP:N  M:XX%  -XXdBm` |

---

## 4. Layout

**Screen dimensions:** 320 × 170 px (logical)

```
┌────────────────────────────────────┐  y=0
│ HUMAN DETECTOR          AP:7 19:41 │  y=0–18   draw_tool_header
├────────────────────────────────────┤  y=18
│                                    │
│         radar PPI canvas           │  y=18–157
│   R = 58 px                        │
│   center: (160, 83)                │
│                                    │
│ >>CONTACT<< BRG:307  AP:7 M:83%   │  y=144–157  (inside canvas)
├────────────────────────────────────┤  y=157
│ OK Calibrate TAB Simple F2 Raise..│  y=157–170  render_key_hints
└────────────────────────────────────┘
```

**Grid:** 3 concentric rings at 0.33R, 0.66R, 1.00R. Cardinal labels N/S/E/W at ring edge, color `_t.muted`.

**Color tokens:**

| Element | Token |
|---|---|
| Grid rings + cardinals | `_t.muted` |
| Sweep arm head | `CYAN_500` |
| Sweep arm trail | `CYAN_500 → _t.muted` (22 steps) |
| Blip active | `SUCCESS` |
| Blip fading (>10 s old) | `_t.muted` |
| Ripple | `CYAN_500` fading by age |
| Status "CONTACT" | `ERROR` |
| Status "SCANNING" | `SUCCESS` |
| Radar background | `_t.bg` |

---

## 5. Controls

| Key | Both modes |
|---|---|
| `TAB` | Toggle between `"simple"` and `"radar"` |
| `OK` | Calibrate (reset engine baseline) |
| `F2` / `KEY2` | Raise threshold |
| `F3` / `KEY3` | Lower threshold |
| `BACK` | Exit |

Key hint bar in simple mode: `[OK] Calibrate | [TAB] Radar | [F2] Raise | [F3] Lower | [BACK] Exit`
Key hint bar in radar mode: `[OK] Calibrate | [TAB] Simple | [F2] Raise | [F3] Lower | [BACK] Exit`

Note: 5 hints exceed the safe 4-pair limit for 320 px. Drop `[F2] Raise` and `[F3] Lower` from the hint bar in radar mode; they remain functional and documented in `help_text`.

---

## 6. `help_text` update

```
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
```

---

## 7. Engine changes

None. `HumanDetectorEngine` is unchanged. `_on_beacon()` in the tool layer gains blip upsert logic alongside the existing `push_rssi()` call.

`_tick_loop()` gains a blip expiry sweep after `engine.tick()`:
```python
now = time.monotonic()
self._blips = {k: v for k, v in self._blips.items() if now - v.last_seen < 15.0}
```

---

## 8. Testing

All new tests in `tests/test_human_detector.py`:

| Test | What it covers |
|---|---|
| `test_blip_angle_stable_for_bssid` | Same BSSID always maps to same angle |
| `test_blip_radius_maps_rssi_strong` | Strong RSSI (-45) → radius ≤ 0.35R |
| `test_blip_radius_maps_rssi_weak` | Weak RSSI (-90) → radius ≥ 0.85R |
| `test_blip_expires_after_15s` | Blip removed from `_blips` after 15 s |
| `test_blip_cap_at_12` | 13th unique BSSID evicts oldest |
| `test_tab_toggles_mode` | TAB switches `_mode` simple↔radar |
| `test_render_radar_does_not_raise` | `render()` in radar mode completes without error |
| `test_render_radar_has_content` | Pixel check: radar canvas is not blank after tick |

---

## 9. Out of scope

- **Raycaster / 3D vaporwave mode** — tracked as a GitHub issue for future work.
- **CSI (Channel State Information)** — ESP32-specific hardware feature, not available on CardputerZero. RSSI variance remains the signal source.
- **Bearing calculation from signal** — angle is hash-stable, not a real compass bearing. The `BRG` field shows the hash-derived angle in degrees, same as the ESP32 reference.
- **New pixie widget** — radar drawing lives in `Canvas` painter methods inside the tool; not extracted to a generic widget.
