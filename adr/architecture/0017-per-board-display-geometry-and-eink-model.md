# ADR-0017

Title: Per-board display geometry, pixel format, and e-ink refresh model
Status: Proposed
Category: Architecture
Tags: [display, hal, capabilities, eink, resolution, pixelformat]
Keywords: display_width, display_height, pixel_format, display_refresh_interval_ms, PixelFormat, EinkDisplay, FramebufferDisplay, FBIOGET_VSCREENINFO, partial refresh, waveshare
Summary: Each board profile owns its display dimensions and pixel format. Display backends are parameterized from DeviceCapabilities, not global constants. E-ink is supported via a dedicated backend with transparent frame throttling; tools may inspect display_refresh_interval_ms to adapt animated behavior.
Related: ADR-0013
Date: 2026-06-26

---

## Context

`DISPLAY_WIDTH = 320` and `DISPLAY_HEIGHT = 170` are compile-time globals in `flint/config.py`. Every board profile — Cardputer, RPi 3B, emulator, FlipperOne — imports these same constants. `FramebufferDisplay.FB_SIZE` is computed at module import time from those globals. `main.py` allocates the render buffer with `DISPLAY_WIDTH * scale` before reading any HAL capability.

This works while all targets share a 320×170 ST7789V display. It breaks as soon as a target has a different display:

- **RPi 3B + ST7789 generic**: 240×320 or 320×240 depending on orientation, not 320×170.
- **Waveshare 2.13" V4 e-ink**: 250×122, 1-bit monochrome, full refresh ~2 s, partial refresh ~0.3 s. RGB565 pixel format does not apply.
- **Future targets**: no constraint to match 320×170.

`DeviceCapabilities` already has `display_width: int` and `display_height: int` fields (ADR-0001), but they carry no per-board information — they are always 320 and 170 via the global constants. The scaffolding is present; the wiring is wrong.

Additionally, two pixie screens hardcode `170` instead of reading from `img.height`:
- `pixie/screens/form_screen_base.py:107` — `content_h = 170 - HEADER_H - ...` (inside `_follow_selection`, called from key handlers, outside a render call)
- `pixie/screens/bootstrap_screen.py:84` — `self._visible_rows(170)` passes a literal

## Decision

### 1. Board profiles own their display geometry

Each board file (`cardputer.py`, `rpi3b.py`, etc.) defines its display dimensions and pixel format directly instead of reading from `DISPLAY_WIDTH/HEIGHT`. The globals in `flint/config.py` remain as the CardputerZero defaults but are no longer the single source of truth.

### 2. `DeviceCapabilities` gains `pixel_format` and `display_refresh_interval_ms`

```python
class PixelFormat(enum.Enum):
    RGB565   = "rgb565"    # ST7789, most TFT displays
    MONO1BIT = "mono1bit"  # e-ink black/white
    GREY4BIT = "grey4bit"  # e-ink greyscale (future)

@dataclass(frozen=True)
class DeviceCapabilities:
    display_width: int
    display_height: int
    pixel_format: PixelFormat = PixelFormat.RGB565
    display_refresh_interval_ms: int = 0   # 0 = no constraint (≥30 fps capable)
    has_keyboard: bool = True
    ...
```

`display_refresh_interval_ms` expresses the minimum time the display needs between full frames. For e-ink full refresh: 2000. For e-ink partial refresh: 300. For TFT: 0.

### 3. Display backends are parameterized from capabilities

`FramebufferDisplay` receives `capabilities: DeviceCapabilities` at construction and:
- Reads actual framebuffer geometry via `FBIOGET_VSCREENINFO` ioctl as the primary source.
- Falls back to `capabilities.display_width/height` if the ioctl fails.
- Computes `FB_SIZE` at `__init__` time, not at module import.

`PygameDisplay` and `WaylandSDLDisplay` read window size from capabilities (via `main.py`) rather than the global `WIN_W/WIN_H`.

### 4. `main.py` reads geometry from HAL capabilities

The render buffer allocation and the bootstrap render loop use `hal.capabilities().display_width/height` instead of `DISPLAY_WIDTH/DISPLAY_HEIGHT`. This makes resolution a runtime property derived from the detected board.

### 5. E-ink display backend with transparent throttling

A new `EinkDisplay` backend implements the `Display` protocol for the Waveshare 2.13" V4 (SSD1680, SPI):

- Converts PIL RGB image to 1-bit monochrome before writing to the panel.
- **Full refresh** every N frames or when the content changes significantly (scene change heuristic).
- **Partial refresh** for incremental updates — only the dirty bounding box is sent.
- Internally drops frames faster than `display_refresh_interval_ms` without propagating exceptions or blocking the render thread. The caller (main loop) continues at 30 fps; the display absorbs excess frames.
- Exposes `refresh_interval_ms` as a property on the `Display` base class (default 0 for TFT backends).

### 6. Tools may inspect `display_refresh_interval_ms` to adapt animated behavior

Transparency is the default: tools that do not check the capability will still work — they just waste some CPU drawing frames that are silently dropped. However, tools with meaningful animation should check and adapt:

- `codegotchi`: when `ctx.capabilities.display_refresh_interval_ms > 0`, switch to a **static display mode** — render one frame, then only re-render on state change (pet tier change, new session, user interaction). The frame counter (`self._frame`) freezes; no per-render increment.
- Any future animated tool follows the same pattern.

### 7. Fix pixie hardcoded `170` values

`form_screen_base._follow_selection()` and `bootstrap_screen._visible_rows()` must derive canvas height from the instance state (stored at render time) rather than the literal `170`.

## Consequences

- All board profiles require a small update to declare their own dimensions and pixel format. The global constants in `config.py` become CardputerZero-specific defaults.
- `FramebufferDisplay` becomes slightly more complex (ioctl read at init), but the mmap/write logic is unchanged.
- The `Display` base class gains one new property (`refresh_interval_ms`); no existing backend is broken.
- Codegotchi gains a low-refresh static mode; this is an explicit adaptation, not a general mechanism.
- `EMULATOR_SCALE` in `flint/config.py` is unaffected — the emulator always scales the CardputerZero logical dimensions.
- Reel compositor (`flint/display/reel_compositor.py`) is explicitly out of scope: it targets a fixed 3840×2040 output for video production, not a hardware display.

## Alternatives Considered

**A — Tools unaware, display backend drops all excess frames silently (fully transparent)**
Rejected. Tools that animate heavily (codegotchi, pwnagotchi) would waste CPU at 30 fps producing frames that are never shown, and users would see static screens with no feedback. The experience degrades without any signal to the tool.

**B — Tools own refresh gating via a `should_render()` hook in the tool contract**
Rejected. This would require every tool to implement the hook, even tools that do not animate. It adds mandatory surface area to the tool contract without benefit for the majority case.

**C — Single `DISPLAY_WIDTH/HEIGHT` env-var override**
Rejected. An env var can change the global constants at process start, but it cannot express per-board pixel format, refresh interval, or the ioctl-backed geometry of the real framebuffer. It also does not fix the compile-time import-order dependency.
