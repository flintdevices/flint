# pixie

Embedded UI kit for small-screen PIL-based devices.

Zero `flint.*` imports. Pillow is the only runtime dependency.

## What it is

pixie provides screens, widgets, navigation, and a render/input loop for devices with a small RGB display (tested at 320×170). It is hardware-agnostic: all platform knowledge enters through five protocol interfaces that the host application implements.

## Install

```bash
pip install pillow
# then copy or symlink pixie/ into your project, or install as a package
```

## Quick start

```python
from PIL import Image
from pixie import (
    AppShell, NavStack,
    MockCapabilities, MockThemeProvider, MockStatusProvider, MockProcessRunner,
    MockRenderTarget,
)
from pixie.screens.list_menu_screen import ListMenuScreen

caps   = MockCapabilities()
theme  = MockThemeProvider()
status = MockStatusProvider()
stack  = NavStack()
stack.push(ListMenuScreen(items=["Option A", "Option B"], title="Menu"))

def make_draw(img):
    return MockRenderTarget(img.width, img.height)

shell = AppShell(stack=stack, theme=theme, status=status, caps=caps, draw_factory=make_draw)

img = Image.new("RGB", (caps.display_width, caps.display_height))
shell.render(img)
shell.on_key("DOWN")
shell.on_key("OK")
```

## Architecture

```
pixie/
├── app_shell.py          # NavStack driver — render + input loop
├── nav_stack.py          # Push/pop Screen stack
├── screen.py             # Screen protocol
├── keys.py               # UP DOWN LEFT RIGHT OK BACK TAB KEY1–KEY5
├── focus.py              # FocusRing for multi-element forms
├── key_hints.py          # Footer hint bar + positional action bar
├── action_bar.py         # render_action_bar (slots over keys 4–8)
├── primitives.py         # draw_tool_header, draw_button, draw_badge, …
├── status_bar.py         # Fixed top bar (module name, battery, time, icons)
├── tokens.py             # Color, spacing, typography constants
├── font.py               # Font loader — host calls configure() at startup
├── render_target.py      # RenderTarget protocol + MockRenderTarget + ClippedDraw
├── capabilities.py       # Capabilities protocol + MockCapabilities
├── theme_provider.py     # ThemeProvider protocol + MockThemeProvider
├── status_provider.py    # StatusProvider protocol + MockStatusProvider
├── process_runner.py     # ProcessRunner protocol + MockProcessRunner
├── command_runner_screen.py
├── screens/              # Ready-made screen classes
└── widgets/              # Widget library
```

## Screens

| Screen | When to use |
|--------|-------------|
| `FormScreenBase` | Base for key-value forms — subclass, do not duplicate |
| `ParamScreen` | Typed parameter form with a RUN button |
| `OutputScreen` | Scrollable text from a subprocess |
| `RichOutputScreen` | Multi-page structured widget layout |
| `CarouselScreen` | LEFT/RIGHT paginated views |
| `DetailScreen` | Single-record detail view |
| `VirtualKeyboardScreen` | On-screen keyboard for text entry |
| `FileBrowserScreen` | Directory navigator |
| `ListMenuScreen` | Scrollable labeled list picker |
| `BootstrapScreen` | Startup splash |
| `WarningScreen` | Full-screen authorization gate |
| `CommandRunnerScreen` | Output driven by a shell command |

## Widgets

| Widget | Interactive |
|--------|-------------|
| `StatCard` | — |
| `StatsGrid` | — |
| `Sparkline` | — |
| `LineChart` | — |
| `ScrollableTable` | — |
| `PieChart`, `StepHistogram`, `InfoPanel`, `BatteryIcon`, `CardGlyph` | — |
| `SignalMeter`, `SpectrumBars`, `FreqDial`, `PulseTrain`, `RadarPulse`, `ProgressBar`, `StepTracker` | — (radio/signal visuals) |
| `Canvas` | — (custom painter) |
| `draw_scrollbar` | — (function) |
| `StringEditor` | yes |
| `Button` | yes |
| `TextInput` | yes |
| `SelectField` | yes |
| `Modal` | yes |
| `ToggleSwitch`, `ContextMenu`, `ButtonPad` | yes |

Widget protocol: `render(draw, img, rect)`. Interactive widgets add `on_key(key) -> bool`.

## Input model

```
UP  DOWN  LEFT  RIGHT  OK  BACK  TAB  KEY1…KEY5 (action slots)  HELP
```

Keyboard is optional. Check `caps.has_keyboard` before rendering text-entry widgets.

## Draw rule

Screens and tools must not call PIL draw methods directly. Use widgets or primitives. Use `Canvas` for visualizations that no widget covers — it hands a `ClippedDraw` to a painter callback, preventing drawing outside the widget's rect.

## Tokens

All colors, spacing, and typography constants live in `pixie/tokens.py`. Never hardcode hex values or raw pixel sizes.

## Running tests

```bash
pip install pillow pytest
pytest
```

No hardware required. All protocols have mock implementations.

## Host integration

The host must:

1. Call `pixie.font.configure(path_sm, path_md, path_lg, path_icon)` before constructing any widget.
2. Implement the five protocols (`Capabilities`, `ThemeProvider`, `StatusProvider`, `ProcessRunner`, `RenderTarget`) or use the provided mocks.
3. Pass a `draw_factory: (Image) -> RenderTarget` to `AppShell`.

See `pixie/CLAUDE.md` for the full agnosticism rules and extraction-readiness checklist.
