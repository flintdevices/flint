# Architecture

## Layer overview

```
APPLaunch (or direct exec)
    └── flint/main.py
            ├── Registry — discovers tools via importlib.walk_packages
            ├── Shell    — menu ↔ tool state machine
            ├── HAL      — mock (FLINT_MOCK_HAL=1) or real
            ├── Display  — pygame (emulator) or framebuffer (device)
            ├── Input    — evdev + WebSocket (device), keyboard + WebSocket (emulator)
            └── WebServer — asyncio thread, screen cast, remote input queue
```

## Threading model

- **Main thread:** input poll → shell.on_key → shell.render → display.show
- **Web server thread:** asyncio event loop, WebSocket connections, screen cast broadcast
- **Tool worker threads:** long HAL ops (wifi_scan, etc.) started from tool.init

HAL calls from worker threads are safe (no global state). Display writes happen only from the main thread.

## UI layer (`flint/ui/`)

The UI layer is the canonical home for all reusable interface components. It sits between the display tokens layer and tool code.

```
tools/            →  flint/ui/widgets/*, flint/ui/screens/*, flint/ui/primitives.py
flint/shell/      →  flint/ui/screens/*, flint/ui/widgets/*
flint/ui/         →  flint/display/theme.py (tokens only)
flint/display/    →  PIL, no internal imports upward
```

### Widget library (`flint/ui/widgets/`)

`StatCard`, `StatsGrid`, `Sparkline`, `LineChart`, `ScrollableTable`, `StringEditor`, `Button`, `TextInput`, `SelectField`, `Modal`.

All follow the `Widget` protocol: `render(draw, img, rect)`.

Interactive widgets (`Button`, `TextInput`, `SelectField`) also expose `on_key(key) -> bool` which returns True when the key was consumed.

### Screens (`flint/ui/screens/`)

`ParamScreen` — form with `ParamDef` fields and a RUN button.
`OutputScreen` — scrollable text output from a subprocess.
`RichOutputScreen` — multi-page widget layout for structured data.

### Focus management (`flint/ui/focus.py`)

`FocusRing` is a pure state tracker for multi-element forms. Tools call `ring.wrap(key)` first; if it returns False the key goes to the focused widget.

### Drawing primitives (`flint/ui/primitives.py`)

`draw_button`, `draw_badge`, `draw_card`, `draw_alert` — semantic UI components built on PIL. `flint/display/theme.py` holds only color/spacing tokens and font loading.

### Key hints (`flint/ui/key_hints.py`)

`render_key_hints(draw, img, hints, has_keyboard=False)` renders a consistent footer bar (13 px high). All tools must use this function — no hardcoded hint strings.

### Device capabilities (`flint/hal/capabilities.py`)

`DeviceCapabilities(has_keyboard, display_width, display_height)` is a frozen dataclass returned by `ctx.capabilities`. The Cardputer and emulator targets have `has_keyboard=True`; Flipper One has `has_keyboard=False`. Widgets that behave differently (e.g., `TextInput`) accept `has_keyboard` as an argument.

## Key decisions

1. **No LVGL** — PIL + pygame for emulator, PIL + mmap for device. Same PIL Image API across both.
2. **importlib discovery** replaces linker section trick from C. `@flint_tool` decorator marks classes.
3. **WebSocket screen cast** broadcasts PIL frames as JPEG. Main thread schedules casts at 10 FPS.
4. **Mock HAL is first-class** — uses SQLite for storage, realistic simulated data. Not a test double.
5. **No shell string to sys_exec** — always `argv: list[str]`. No shell injection by construction.
6. **Flipper One is a placeholder** — `TARGET_FLIPPERONE` constant exists, raises `NotImplementedError` on use.
7. **Clean layer graph** — no re-export shims; each layer imports only from layers below it in the stack.
