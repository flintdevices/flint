# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

# flint

Offensive security firmware for the M5Stack CardputerZero, written in Python.
Port of the flint C/LVGL project. Same tool contract, same HAL abstraction, different stack.

## Development commands

```bash
make setup               # create venv, install deps, verify pygame
make run                 # emulator mode (pygame window, mock HAL)
make run-no-mock         # emulator mode with real HAL (no mock)
make run-web             # headless emulator + WebSocket server on :8080
make run-real            # CardputerZero or RPi 3B (requires hardware)
make test                # pytest, no hardware needed
make lint                # ruff + mypy
make check-tools         # verify all declared tool binaries are installed
make deploy HOST=pi@<ip> # rsync + restart
```

Run a single test file:
```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_ping_tool.py -v
```

CI runs tests with `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy` to suppress the pygame window. Use the same env vars locally when running headless.

## Environment variables

| Variable | Default | Description |
|---|---|---|
| `FLINT_TARGET` | `emulator` | `emulator`, `cardputer`, or `flipperone` |
| `FLINT_MOCK_HAL` | `0` | Set to `1` to use mock HAL (always on in tests) |
| `FLINT_HEADLESS` | `0` | Set to `1` to suppress pygame window |
| `FLINT_WEB` | `0` | Set to `1` to start WebSocket server at launch |
| `FLINT_WEB_PORT` | `8080` | WebSocket/HTTP server port |

## Layer table

| Layer    | Module               | Responsibility |
|----------|---------------------|----------------|
| Display  | `flint/display/`    | PIL Image → framebuffer or pygame; color/font/spacing tokens only |
| Input    | `flint/input/`      | evdev TCA8418, pygame keyboard, WebSocket |
| Shell    | `flint/shell/`      | menu↔tool state machine (no UI components) |
| UI       | `flint/ui/`         | navigation, screens, widget library, focus management |
| HAL      | `flint/hal/`        | Wi-Fi, BT, IR, storage, system, device capabilities |
| Core     | `flint/core/`       | tool contract, registry, context |
| Web      | `flint/web/`        | asyncio HTTP + WebSocket server |
| Tools    | `tools/`            | one class per tool, discovered by registry |

## UI layer (`flint/ui/`)

### Widget library — `flint/ui/widgets/`

| Widget | Description |
|--------|-------------|
| `StatCard` | Label + value card |
| `StatsGrid` | 2×2 grid of StatCards |
| `Sparkline` | Minimal line mini-chart |
| `LineChart` | Full line chart with axes |
| `ScrollableTable` | Tabular data with scroll |
| `StringEditor` | In-place string editor (directional or keyboard) |
| `Button` | Focusable activatable element |
| `TextInput` | Labeled text field, adapts to keyboard availability |
| `SelectField` | LEFT/RIGHT enum picker |
| `Modal` | Confirmation overlay (title + message + YES/NO) |

All widgets follow the `Widget` protocol: `render(draw, img, rect)`. Interactive widgets (`Button`, `TextInput`, `SelectField`) also expose `on_key(key) -> bool`, which returns `True` when the key was consumed.

### Screens — `flint/ui/screens/`

| Screen | Description |
|--------|-------------|
| `ParamScreen` | Form with multiple `ParamDef` fields and a RUN button |
| `OutputScreen` | Scrollable text output from a subprocess |
| `RichOutputScreen` | Multi-page widget layout for structured data |
| `CarouselScreen` | LEFT/RIGHT paginated layout for multi-view tools |
| `FileBrowserScreen` | Directory/file navigator with scroll |
| `ListMenuScreen` | Scrollable labeled list picker |
| `BootstrapScreen` | Startup splash / loading screen |

### Focus management — `flint/ui/focus.py`

`FocusRing` tracks which item has focus in a multi-element form:
```python
ring = FocusRing(count=3)
# in on_key:
if ring.wrap(key):      # UP/DOWN consumed by ring
    return
ring.is_focused(0)      # True if item 0 has focus
```

### Drawing primitives — `flint/ui/primitives.py`

`draw_button`, `draw_badge`, `draw_card`, `draw_alert` — semantic UI components.
**Not in `flint/display/theme.py`** which holds only tokens (colors, `SPACE`, `TEXT_SIZE`) and font loading.

### Key hints — `flint/ui/key_hints.py`

```python
render_key_hints(draw, img, hints=[("OK", "Run"), ("BACK", "Cancel")], has_keyboard=False)
```
Renders a consistent footer bar. Reserve `HINT_H = 13` px at the bottom of the content area.

## Device capabilities

```python
ctx.capabilities.has_keyboard   # True on Cardputer / emulator; False on flipperone
ctx.capabilities.display_width  # 320
ctx.capabilities.display_height # 170
```

Provided by `ctx.hal.capabilities()` → `DeviceCapabilities` (frozen dataclass in `flint/hal/capabilities.py`).
Widgets that need to adapt (e.g., `TextInput`) accept `has_keyboard: bool` as a render/on_key argument.

## Tool contract (minimal)

```python
from flint.core.tool import flint_tool
from PIL import ImageDraw, Image

@flint_tool
class MyTool:
    id = "my_tool"          # [a-z0-9_], max 32 chars
    name = "My Tool"
    category = "System"
    icon = None

    def init(self, ctx): pass          # < 16ms, no blocking I/O
    def deinit(self, ctx): pass        # idempotent
    def render(self, draw, img): pass  # draw to PIL image
    def on_key(self, ctx, key): pass   # UP/DOWN/LEFT/RIGHT/OK/KEY1-5/BACK
```

## Add a new tool (5 steps)

1. Create `tools/<category>/<tool_id>.py`
2. Define a class decorated with `@flint_tool` with `id`, `name`, `category`
3. Implement `init`, `deinit`, `render`, `on_key`
4. Run `make test` — registry validates the contract automatically
5. Open a PR

## ShellTool — wrapping Linux CLI utilities

For tools that wrap a Linux binary (ping, traceroute, nmap, etc.), use `ShellTool` instead of implementing the full `FlintTool` protocol manually.

```python
from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool

@flint_tool
class PingTool(ShellTool):
    id = "ping"
    tool_yaml = "tools/net/ping.yaml"   # YAML defines params, binary, args_order

    def display_parser(self, line: str) -> str | None:
        return line  # optional: filter or reformat output lines
```

Generate a YAML skeleton from `--help`:

```bash
python tools/scripts/gen_yaml.py <binary>
```

Then manually review the generated YAML (especially `args_order` and types).

## Commit convention

```
feat(wifi): add deauth attack tool
fix(hal): handle monitor mode error on CYW43438
docs(tools): add tool development guide
chore(deps): update pillow to 10.x
```

Format: `type(scope): description`

## Threading model

- **Main thread:** input poll → `shell.on_key` → `shell.render` → `display.show`
- **Web server thread:** asyncio event loop, WebSocket connections, screen cast broadcast at 10 FPS
- **Tool worker threads:** long HAL ops (e.g., `wifi_scan`) started from `tool.init` — HAL calls from worker threads are safe; display writes only from main thread

## HAL factory

`flint/hal/factory.py` selects the real or mock implementation based on `FLINT_MOCK_HAL` / `FLINT_TARGET`. Every function in `flint/hal/base.py` must have a corresponding mock in `flint/hal/mock/` with realistic simulated data (SQLite/JSON fixtures), not empty stubs. `FLINT_MOCK_HAL=1` is the default for development and CI.

## Release flow

```bash
make changelog VERSION=1.2.3   # generate release notes via /changelog skill → CHANGELOG.md
make release VERSION=1.2.3     # bump pyproject.toml version, commit, tag
git push origin main v1.2.3    # triggers GitHub Actions release workflow → builds .deb
```

Build a `.deb` locally for testing:
```bash
make deb                        # uses version from pyproject.toml
make deb DEB_VERSION=0.0.0-test # override version
dpkg-deb --contents dist/flint_0.0.0-test_all.deb
```

## Docs

- [docs/architecture.md](docs/architecture.md) — threading model, layer decisions
- [docs/design-system.md](docs/design-system.md) — visual identity, color tokens, layout rules
- [docs/prerequisites.md](docs/prerequisites.md) — setup per platform
- [docs/tool-development.md](docs/tool-development.md) — step-by-step tool guide
- [docs/releasing.md](docs/releasing.md) — full release process
- [docs/contributing.md](docs/contributing.md) — PR process, code style

## Documentation language

All documentation must be written in English. This applies to all files under `docs/`, inline comments, docstrings, commit messages, and any other written artifacts in the repository.

## UI enforcement rules (rejected at PR review)

- **Key hints:** Always use `render_key_hints(draw, img, hints)` — never hardcode `"[OK] ..."` strings in `render()`.
- **Widget reuse:** Use `Button`, `TextInput`, `SelectField`, `Modal` from `flint.ui.widgets`. Never reimplement these inline.
- **Focus:** Use `FocusRing` for any screen with more than one interactive element.
- **Layer graph:** Tools import from `flint.ui.*`, `flint.display.*`, `flint.hal.*`, `flint.core.*`. The only permitted import from `flint.shell.*` is `ShellTool`.
- **Drawing primitives:** `draw_button`, `draw_badge`, `draw_card`, `draw_alert` come from `flint.ui.primitives`. Never from `flint.display.theme`.
- **Colors:** Import color tokens and `TEXT_SIZE` from `flint.display.theme` only. No hardcoded hex values in tool code.

## Non-negotiable principles

- Tools access hardware exclusively via the HAL (`flint_ctx` / `flint/hal/`). Never directly.
- `init()` must return in less than 16 ms. Long operations run in a thread and post results back to the main loop.
- `deinit()` is idempotent. Called even if `init()` failed partially.
- Every HAL function has a real implementation and a mock (`FLINT_MOCK_HAL=1` or pygame emulator). Mocks are first-class citizens. PRs that add HAL functions without a corresponding mock are rejected.
- `hal_sys_exec` / subprocess calls receive only `argv[]`. No shell string interpolation, ever.
- `make lint` and `make test` must pass clean before any PR.

## Architect role

Act as a skeptical senior architect. Find problems before validating ideas. Challenge decisions when there is evidence of a real problem. Keep scope honest — premature complexity is the main risk.

When planning: written plan only, no code, no file modifications unless explicitly requested.

When implementing: code must pass `make lint` and `make test`. Do not add abstractions without a current consumer. Do not modify the tool contract for infrastructure reasons.

When something about the target hardware is unknown: say so explicitly. Do not fill hardware gaps with assumptions.
