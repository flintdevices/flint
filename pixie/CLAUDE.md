# pixie — UI Kit

`pixie` is an embedded UI kit for small-screen devices. It is a standalone Python package: **zero `flint.*` imports**, Pillow as the only runtime dependency. Flint wires its HAL and context into pixie via protocol implementations; pixie itself is unaware of Flint.

## Agnosticism rules

- No `from flint.*` or `import flint.*` anywhere in `pixie/`. Violations break extraction.
- Pillow (`PIL`) is the only external dependency.
- All hardware knowledge lives behind the `Capabilities` protocol. Pixie queries `caps.has_keyboard`, `caps.display_width`, and `caps.display_height` — it never reads a file, environment variable, or platform constant.
- Fonts are configured by the host at startup via `pixie.font.configure()`. Pixie never loads font paths on its own.
- All status data (battery, time, icons) is sourced from the `StatusProvider` protocol. Pixie never calls HAL functions directly.

## Input model

Pixie is keyboard-optional. The baseline input surface is:

```
UP  DOWN  LEFT  RIGHT  OK  BACK  TAB  KEY1…KEY5  HELP
```

`KEY1`–`KEY5` are action slots: on the CardputerZero they are the number keys 4–8 under the display (ADR-0022). Every screen must remain operable with `OK` + `BACK` + arrows alone; slots are shortcuts. `HELP` is consumed by the host (Flint's `ToolScreen`). `TAB` advances focus between fields. Never assume a physical keyboard is present — check `caps.has_keyboard` when rendering text inputs.

## Render-scale and LogicalImage (ADR-0013)

`img` passed to `screen.render(draw, img, theme)` **always reports logical dimensions** (`caps.display_width × caps.display_height`, i.e. 320×170). When `render_scale > 1` (HiDPI emulator), `AppShell` wraps the physical PIL canvas in a `LogicalImage` proxy before passing it to screens.

Rules for screen and widget authors:

- Use `img.width` / `img.height` for layout geometry. These always equal `caps.display_width` / `caps.display_height`.
- Do **not** call raw PIL operations that depend on physical pixel count: `img.tobytes()`, `img.getdata()`, `img.getpixel()`, `img.putpixel()`, `img.save()`, or direct array access.
- Overlay compositing via `img.paste(overlay, (0, 0), overlay)` is safe — `LogicalImage.paste()` scales the RGBA overlay internally and only composites where alpha > 0, so existing pixels outside the overlay region are preserved.
- **Never use `img.paste(rgb_image)` (no mask) when drawing a partial region.** A full-canvas RGB paste replaces the entire physical buffer, downsampling and re-upsampling all prior ScaledDraw content (fonts, lines) and blurring them.
- All `draw.*` calls (`text`, `rectangle`, `line`, `ellipse`) receive logical coordinates. `ScaledDraw` multiplies them by `scale` before writing to the physical canvas.
- Never assume `img` is a bare `PIL.Image`. It may be a `LogicalImage` proxy.

## Draw-free rule

Tools and screens **must not call PIL draw methods directly**. All drawing goes through:
1. Widgets (`Widget` protocol: `render(draw, img, rect)`)
2. Primitive helpers (`draw_tool_header`, `draw_button`, etc. from `pixie.primitives`)
3. `Canvas` — the explicit and only exception

`Canvas` is a widget that hands a `ClippedDraw` to a painter callback. Use it when no widget covers the visualization (e.g., custom signal graphs, packet diagrams). All other direct drawing is a contract violation.

## Widget catalog — `pixie/widgets/`

| Widget | Protocol | Description |
|--------|----------|-------------|
| `StatCard` | render-only | Label + value card |
| `StatsGrid` | render-only | 2×2 grid of StatCards |
| `Sparkline` | render-only | Minimal line mini-chart |
| `LineChart` | render-only | Full line chart with axes |
| `ScrollableTable` | render-only | Tabular data with scroll |
| `StringEditor` | interactive | In-place string editor (directional or keyboard) |
| `Button` | interactive | Focusable activatable element |
| `TextInput` | interactive | Labeled text field, adapts to `has_keyboard` |
| `SelectField` | interactive | LEFT/RIGHT enum picker |
| `Modal` | interactive | Confirmation overlay (title + message + YES/NO) |
| `Canvas` | render-only | Clipped surface for custom painter callbacks |
| `ButtonPad` | interactive | Remote-control grid of pictogram keys with 2-D focus (`PadButton`, `draw_glyph`) |
| `SignalMeter` | render-only | Segmented strength bar + WEAK/FAIR/STRONG word + dBm (`signal_quality()` is the pure mapping) |
| `ProgressBar` | render-only | Thin 0..1 bar for timeouts and known totals |
| `RadarPulse` | render-only | Expanding rings, phase supplied by the caller's clock — "the radio is active" |
| `StepTracker` | render-only | Numbered steps (done / current / next) for multi-step flows |
| `PulseTrain` | render-only | Square-wave picture of signed-µs pulses (`pulse_points()` does the layout) |
| `FreqDial` | render-only | Radio-style tuning ruler with a centre pointer and known-frequency marks |
| `SpectrumBars` | render-only | Bar spectrum with dBm grid, peak highlight, sweep cursor and x-axis labels |
| `ToggleSwitch` | interactive | On/off switch |
| `ContextMenu` | interactive | Popup action list over a screen |
| `InfoPanel` | render-only | Titled key-value panel |
| `PieChart` | render-only | Proportional pie chart |
| `StepHistogram` | render-only | Step-shaped histogram |
| `BatteryIcon` | render-only | Battery glyph for the status bar |
| `CardGlyph` | render-only | Card/tag pictogram |
| `draw_scrollbar` | function | Vertical scrollbar; renders only when `total > visible` |

All widgets follow the `Widget` protocol: `render(draw, img, rect)`. Interactive widgets also expose `on_key(key) -> bool`, returning `True` when the key was consumed.

## Screen catalog — `pixie/screens/`

| Screen | Description |
|--------|-------------|
| `FormScreenBase` | Base class for key-value forms: header, scrollable rows, button row, scrollbar, footer. With a keyboard the submit action is key 4 only (`KEY1` → `"SUBMIT"` from any field, shown on the action bar) and no on-screen button is drawn; without one (`has_keyboard=False`) the on-screen button and a text footer are used instead. Override `_action_labels()` to add slot actions. Subclass — do not duplicate. |
| `ParamScreen` | Form with typed `ParamDef` fields and a RUN button (thin wrapper over `FormScreenBase`). |
| `OutputScreen` | Scrollable text output from a subprocess. |
| `RichOutputScreen` | Multi-page widget layout for structured data. |
| `CarouselScreen` | LEFT/RIGHT paginated layout for multi-view tools. |
| `DetailScreen` | Single-record detail view. |
| `VirtualKeyboardScreen` | On-screen keyboard for text entry without a physical keyboard. |
| `FileBrowserScreen` | Directory/file navigator with scroll. |
| `ListMenuScreen` | Scrollable labeled list picker. |
| `BootstrapScreen` | Startup splash / loading screen. |
| `WarningScreen` | Full-screen authorization gate; blocks until user presses OK. |
| `CommandRunnerScreen` | Output screen driven by a shell command string; uses `ProcessRunner` (lives in `pixie/command_runner_screen.py`). |

## Protocols consumed by pixie

| Protocol | Purpose | Mock |
|----------|---------|------|
| `RenderTarget` | Draw surface (subset of `ImageDraw`) | `MockRenderTarget` |
| `Capabilities` | `has_keyboard`, `display_width`, `display_height` | `MockCapabilities` |
| `ThemeProvider` | Returns a `Theme` object | `MockThemeProvider` |
| `StatusProvider` | `module_name`, `battery`, `status_icons`, `time_str` | `MockStatusProvider` |
| `ProcessRunner` | Runs subprocesses for `CommandRunnerScreen` | `MockProcessRunner` |

Import mocks from `pixie` top-level for unit tests. No HAL needed.

## AppShell

`AppShell` owns the `NavStack` and drives the render/input loop. Instantiate it with all five providers:

```python
from pixie import AppShell, NavStack
shell = AppShell(stack=nav, theme=theme, status=status, caps=caps, draw_factory=make_draw)
# render loop:
shell.render(img)
# input:
shell.on_key(key)
```

`draw_factory` is a callable `(Image) -> RenderTarget`. For Flint the factory returns a `ScaledDraw`; for tests it can return `MockRenderTarget`.

## Screen protocol

```python
class Screen(Protocol):
    @property
    def module_name(self) -> str: ...
    def render(self, draw, img, theme) -> None: ...
    def on_key(self, key) -> str | None: ...
```

Return `"BACK"` from `on_key` to pop the screen. Return `"RELOAD"` to signal the host shell to restart.

## Focus management

`FocusRing` tracks focus across multiple interactive elements:

```python
ring = FocusRing(count=3)
if ring.wrap(key):   # consumes UP/DOWN
    return
ring.is_focused(0)
```

`FormScreenBase` manages focus internally — do not layer a second `FocusRing` on top of it.

## Footer: key hints or action bar (ADR-0022)

A screen draws exactly one footer:

```python
from pixie import render_key_hints, render_action_bar, HINT_H

# Text footer — physical key names (OK, ESC, TAB), up to 4 hints:
render_key_hints(draw, img, hints=[("OK", "Run"), ("ESC", "Cancel")])

# Positional action bar — one slot over each action key (KEY1…KEY5):
render_action_bar(draw, img, ["Save", "Delete"])
```

`HINT_H` and `ACTION_BAR_H` are equal (ADR-0024) — both footers reserve the same total height, so a screen's content area never resizes when it switches between the two. Reserve whichever constant matches the footer actually drawn that frame for your content-bottom boundary (see `ListMenuScreen`/`FileBrowserScreen`/`FormScreenBase` for screens that pick per instance/state). Action-bar slots have fixed geometry (`SLOT_CENTERS`, 52 px wide) so they never overlap; labels must fit `LABEL_MAX_W` (48 px). Never hardcode `"[OK] ..."` strings in `render()`.

A screen may expose `has_help` (bool); `AppShell` then shows the `h:help` marker in the status bar.

## Tokens — `pixie/tokens.py`

Single source of truth for colors, spacing (`SPACE`), and typography (`TEXT_SIZE`). `flint.display.theme` re-exports everything from here for backward compatibility. Never hardcode hex values or raw pixel constants.

## Extraction-readiness checklist

Pixie can be extracted into its own repo when all of the following remain true:

- [ ] `grep -r "flint" pixie/` returns zero hits (excluding comments and this file)
- [ ] `pip install pillow` is the complete runtime install
- [ ] `python -c "import pixie"` works in a fresh venv with only Pillow installed
- [ ] All five protocols have mocks exportable from `pixie` top-level
- [ ] No font file paths are hardcoded inside `pixie/`; host calls `pixie.font.configure()` at startup
- [ ] `pixie/tokens.py` is the sole origin of all color and spacing constants
- [ ] No subprocess or OS calls in `pixie/` except through the `ProcessRunner` protocol
