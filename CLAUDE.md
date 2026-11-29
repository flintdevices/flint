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
| `FLINT_WEB_PORT` | `8080` | Default WebSocket/HTTP server port; a port saved in the Web Server tool overrides it |

## Layer table

| Layer    | Module               | Responsibility                                                                              | Guidelines |
|----------|---------------------|---------------------------------------------------------------------------------------------|------------|
| Display  | `flint/display/`    | PIL Image → framebuffer or pygame; color/font/spacing tokens only                           | — |
| Input    | `flint/input/`      | evdev TCA8418, pygame keyboard, WebSocket                                                   | — |
| Shell    | `flint/shell/`      | menu↔tool state machine (no UI components)                                                 | — |
| UI kit   | `pixie/`            | Standalone widget/screen kit — zero `flint.*` imports, Pillow-only                         | [pixie/CLAUDE.md](pixie/CLAUDE.md) |
| UI       | `flint/ui/`         | Adapter: wires `FlintContext` providers into pixie; re-exports screens, widgets, primitives | [flint/ui/CLAUDE.md](flint/ui/CLAUDE.md) |
| HAL      | `flint/hal/`        | Wi-Fi, BT, IR, storage, system, device capabilities                                        | [flint/hal/CLAUDE.md](flint/hal/CLAUDE.md) |
| Core     | `flint/core/`       | tool contract, registry, context                                                            | — |
| Web      | `flint/web/`        | asyncio HTTP + WebSocket server                                                             | — |
| Tools    | `tools/`            | one class per tool, discovered by registry                                                  | [tools/CLAUDE.md](tools/CLAUDE.md) |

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
    def on_key(self, ctx, key): pass   # UP/DOWN/LEFT/RIGHT/OK/TAB/KEY1-5/BACK
```

See [tools/CLAUDE.md](tools/CLAUDE.md) for the full tool development guide.

## Physical keyboard reference

Source of truth: [CardputerZero key specification](https://cardputer.cc/#/documents/cp0-keys) (official hardware docs).

- **BACK** = physical **ESC** key. Short press → `BACK`. Long press is the device's "return to HOME" gesture — flint already surfaces this as `LONG_BACK` (see `tools/system/home.py`, `pixie/screens/list_menu_screen.py`).
- **TAB** = physical **TAB** key. Short press → `TAB`. Long press is reserved by the OS for AI voice input (not yet implemented upstream); flint does not currently treat a held `TAB` as a distinct event.
- **KEY1–KEY5** are not yet confirmed against physical evdev scancodes (see the TODO in `flint/input/evdev_input.py`). The manufacturer's own UI guidance recommends the five number keys below the display (**4 5 6 7 8**) as the primary action row, with icon centers at x = `180, 236, 292, 348, 404`, y = `153`. Treat this as the working assumption, not a confirmed mapping — per the "do not fill hardware gaps with assumptions" rule below.
- **fn** combinations expose `F1`–`F12` (fn+1‑9 = F1‑F9, fn+0 = F10, fn+O = F11, fn+P = F12) plus media/brightness/navigation shortcuts (fn+Z/X/C/F = arrow keys, recommended to also work *without* fn outside text-input mode). [ADR-0012](adr/architecture/0012-action-key-priority-order.md) deliberately exposes only `F1`–`F4` in the footer — the rest of the fn row is unused by flint today.

## Default device credentials

The default username and password on the device (SSH, `make deploy`, etc.) are both `pi`. The default hostname is `cpz`.

## Threading model

- **Main thread:** input poll → `shell.on_key` → `shell.render` → `display.show`
- **Web server thread:** asyncio event loop, WebSocket connections, screen cast broadcast at 10 FPS
- **Tool worker threads:** long HAL ops (e.g., `wifi_scan`) started from `tool.init` — HAL calls from worker threads are safe; display writes only from main thread

## Device capabilities

```python
ctx.capabilities.has_keyboard   # True on Cardputer / emulator; False on flipperone
ctx.capabilities.display_width  # 320
ctx.capabilities.display_height # 170
```

Provided by `ctx.hal.capabilities()` → `DeviceCapabilities` (frozen dataclass in `flint/hal/capabilities.py`).

## Commit convention

```
feat(wifi): add deauth attack tool
fix(hal): handle monitor mode error on CYW43438
docs(tools): add tool development guide
chore(deps): update pillow to 10.x
```

Format: `type(scope): description`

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
- [docs/flint-cli.md](docs/flint-cli.md) — flint-cli usage, architecture, adding CLI support to a tool
- [docs/releasing.md](docs/releasing.md) — full release process
- [docs/contributing.md](docs/contributing.md) — PR process, code style
- [CardputerZero key specification](https://cardputer.cc/#/documents/cp0-keys) — official physical key behavior, modifier keys, fn combinations
- [CardputerZero app development guidelines](https://cardputer.cc/#/documents/cp0-dev) — official AppStore metadata, permissions, fonts, storage conventions (see `app-builder.json`)

## Documentation language

All documentation must be written in English. This applies to all files under `docs/`, inline comments, docstrings, commit messages, and any other written artifacts in the repository.

## Non-negotiable principles

- Tools access hardware exclusively via a HAL port — `FlintHAL` (`flint/hal/`), `Display` (`flint/display/`), or `Input` (`flint/input/`) — never a driver directly.
- `init()` must return in less than 16 ms. Long operations run in a thread and post results back to the main loop.
- `deinit()` is idempotent. Called even if `init()` failed partially.
- Every HAL function has a real implementation and a mock. Mocks are first-class citizens. PRs that add HAL functions without a corresponding mock are rejected.
- `hal_sys_exec` / subprocess calls receive only `argv[]`. No shell string interpolation, ever.
- `make lint` and `make test` must pass clean before any PR.
- **ShellTool subclasses must override `_build_argv`, not `_start_run`.** Copy-pasting `_start_run` silently bypasses `process_runner` injection and breaks integration tests. `OutputScreen` and `RichOutputScreen` own their footers — tools must not add a second `render_key_hints` call on top. (ADR-0011)
- **Key priority order:** `OK` → `BACK` → `TAB` → `F1` → `F2` → `F3` → `F4`. No action may claim a lower-priority key while a higher-priority key is idle. `BACK` always exits/cancels. (ADR-0012)
- **`img` in `render()` always carries logical dimensions (320×170).** Use `img.width`/`img.height` for layout. Never call raw PIL ops (`tobytes`, `getpixel`, `putpixel`, direct array access) on `img` — pass through `draw.*` or use the safe overlay pattern: `img.paste(rgba_overlay, (0,0), rgba_overlay)`. Never `img.paste(rgb_image)` without a mask — that replaces the entire canvas and blurs all prior ScaledDraw content. (ADR-0013)

## Architect role

Act as a skeptical senior architect. Find problems before validating ideas. Challenge decisions when there is evidence of a real problem. Keep scope honest — premature complexity is the main risk.

When planning: written plan only, no code, no file modifications unless explicitly requested.

When implementing: code must pass `make lint` and `make test`. Do not add abstractions without a current consumer. Do not modify the tool contract for infrastructure reasons.

When something about the target hardware is unknown: say so explicitly. Do not fill hardware gaps with assumptions.

## ADRs

Consult `adr/INDEX.md` before architectural decisions, library choices, infrastructure changes, or anything with lasting impact.
Use the `adr-reader` skill to load only the relevant context.
Use the `adr-writer` skill to record new decisions.
