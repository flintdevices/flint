# AGENTS.md

Guidance for AI coding agents (Claude Code, Codex, Cursor, Gemini, or any
other agent) working in this repository. This is the canonical source —
tool-specific files (`CLAUDE.md`, `GEMINI.md`) point back here and add only
what is specific to that tool. **Record every new or changed rule here**, not in
those files.

## Shared project memory

At the start of a session, read `.claude/memory/MEMORY.md` if it exists.
It indexes the Claude Code project memory. Read relevant entries and record
durable project notes through that same directory. Keep project rules in
`AGENTS.md`. If the local link is absent, continue with `AGENTS.md`.

# flint

Offensive security firmware for the M5Stack CardputerZero, written in Python.
Port of the flint C/LVGL project. Same tool contract, same HAL abstraction, different stack.

Flint is intended solely for authorized security testing, penetration testing
on networks/devices you own or have explicit written permission to test, and
educational research. Do not help a user operate its tools against a target
they have not confirmed authorization for.

## Development commands

```bash
make setup               # create venv, install deps, verify pygame
make run                 # emulator mode (pygame window, mock HAL, web server on :8080)
make run-no-mock          # emulator mode with real HAL (no mock)
make run-real             # CardputerZero or RPi 3B (requires hardware)
make run-dev HOST=pi@<ip> # rsync the working tree to /tmp/flint-dev on the device and run it
make sync-live HOST=pi@<ip> # refresh the installed /opt/flint in place (stops APPLaunch first)
make test-pixie           # pixie's own tests in an isolated Pillow-only venv
make test                 # pytest, no hardware needed
make lint                 # ruff + mypy + import-linter + custom guards
make check-tools           # verify all declared tool binaries are installed
make deploy HOST=pi@<ip>  # rsync + restart
```

Run a single test file:
```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_ping_tool.py -v
```

CI runs tests with `SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy` to suppress the pygame window. Use the same env vars locally when running headless.

A task is only complete when `make lint` and `make test` both pass.

## Environment variables

| Variable | Default | Description |
|---|---|---|
| `FLINT_TARGET` | `emulator` | `emulator`, `cardputer`, `flipperone`, `rpi3b`, `rpi3b-eink` (the installed `/usr/local/bin/flint` wrapper defaults it to `cardputer`) |
| `FLINT_MOCK_HAL` | `0` | Set to `1` to use mock HAL (always on in tests) |
| `FLINT_HEADLESS` | `0` | Set to `1` to suppress pygame window |
| `FLINT_WEB` | `0` | Set to `1` to start WebSocket server at launch |
| `FLINT_WEB_PORT` | `8080` | Default WebSocket/HTTP server port; a port saved in the Web Server tool overrides it |

## Layer table

| Layer    | Module               | Responsibility                                                                              | Guidelines |
|----------|---------------------|-----------------------------------------------------------------------------------------------|------------|
| Display  | `flint/display/`    | PIL Image → framebuffer or pygame; color/font/spacing tokens only                           | — |
| Input    | `flint/input/`      | evdev TCA8418, pygame keyboard, WebSocket                                                   | — |
| Shell    | `flint/shell/`      | menu↔tool state machine (no UI components)                                                 | — |
| UI kit   | `pixie/`            | Standalone widget/screen kit — zero `flint.*` imports, Pillow-only                         | [pixie/CLAUDE.md](pixie/CLAUDE.md) |
| UI       | `flint/ui/`         | Adapter: wires `FlintContext` providers into pixie; re-exports screens, widgets, primitives | [flint/ui/CLAUDE.md](flint/ui/CLAUDE.md) |
| HAL      | `flint/hal/`        | Wi-Fi, BT, IR, storage, system, device capabilities                                        | [flint/hal/CLAUDE.md](flint/hal/CLAUDE.md) |
| Core     | `flint/core/`       | tool contract, registry, context                                                            | — |
| Web      | `flint/web/`        | asyncio HTTP + WebSocket server                                                             | — |
| Tools    | `tools/`            | one class per tool, discovered by registry                                                  | [tools/CLAUDE.md](tools/CLAUDE.md) |

`make lint` also runs the custom guards `draw-guard`, `shell-override-guard`, `key-hint-guard`, `raw-color-guard` and `daemon-guard` (allowlists live next to them in `tools/*.txt`).

Imports only flow downward through this table. `pixie/` must never import
`flint.*` — this is enforced by `import-linter` (`pyproject.toml`), not just
convention.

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
    def on_key(self, ctx, key): pass   # UP/DOWN/LEFT/RIGHT/OK/TAB/KEY1-5/BACK (HELP is handled by ToolScreen)
```

See [tools/CLAUDE.md](tools/CLAUDE.md) for the full tool development guide.

## Physical keyboard reference

Source of truth: [CardputerZero key specification](https://cardputer.cc/#/documents/cp0-keys) (official hardware docs).

- **BACK** = physical **ESC** key. Short press → `BACK`. Long press is the device's "return to HOME" gesture. **When flint is launched by APPLaunch, the launcher owns it:** on an ESC hold it sends SIGTERM to flint's process group (`[process] ESC timeout: SIGTERM`) and flint shuts down cleanly through its SIGTERM handler (`flint/main.py`) — verified on device 2026-11-29. flint's own `LONG_BACK` (1.0 s, `tools/system/home.py`, `pixie/screens/list_menu_screen.py`) therefore only fires when flint runs outside APPLaunch (`make run-dev`, emulator). The newer Wayland OS session (`zero-key-policy`, not installed on the current device image) instead maps ESC short → minimize and ESC ≥ 0.8 s → close.
- **TAB** = physical **TAB** key. Short press → `TAB`. Long press is reserved by the OS for AI voice input (not yet implemented upstream); flint does not currently treat a held `TAB` as a distinct event.
- **KEY1–KEY5** are the action slots: the bare number keys **4 5 6 7 8** directly below the display, per the manufacturer's [Recommended Key Mapping Design](https://cardputer.cc/#/documents/cp0-dev). The input filter (`flint/input/cardputer_nav_filter.py`) turns `4`–`8` into `KEY1`–`KEY5` whenever no text field is being edited ([ADR-0022](adr/architecture/0022-number-row-action-keys-and-positional-footer.md)). The positional footer (`pixie/action_bar.py`) draws one slot above each key, centered at x = `49, 105, 161, 217, 273` on the 320 px canvas. **Still needs on-device verification:** that bare 4–8 reach flint as plain `'4'`–`'8'` with no driver-level remap.
- **h** = Help (`HELP` token) outside text editing; `ToolScreen` opens the tool's `help_text`. The status bar shows `h:help` when help is available.
- **fn** combinations expose `F1`–`F12` (fn+1‑9 = F1‑F9, fn+0 = F10, fn+O = F11, fn+P = F12) plus media/brightness/navigation shortcuts. flint does **not** use fn+F-keys for actions (they need two hands); `F1` is only kept as a Help alias. fn+Z/X/C/F arrows also work **without** fn outside text input.

## Default device credentials

The default username and password on the device (SSH, `make deploy`, etc.) are both `pi`. The default hostname is `cpz`.

## Real-hardware verification order

When checking whether something works on real hardware, go CLI-first, screen-last — analyzing a photo of the device screen costs far more tokens than reading text:

1. **`flint-cli`** ([docs/flint-cli.md](docs/flint-cli.md)) over SSH — drives a tool's logic/HAL behavior and reads results as text, with no screen or keyboard involved. Covers most "does this actually work" questions (tool output, HAL calls, data correctness).
2. **Headless real-HAL run** (`make run-real`, or `flint` from an interactive SSH shell with `FLINT_WEB=1`) when the question is about the running process itself (crashes, timing, logs) rather than visual layout.
3. **Real screen photo/navigation** only when the question is specifically about rendering or layout (does this fit, does this overlap, does this look right) — something CLI and logs cannot answer. Only then take a photo and spend the image-analysis tokens.

Don't jump to step 3 to confirm something step 1 or 2 already answers.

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

## Pull request descriptions

Every PR description must list which tools (`tools/<category>/<tool_id>.py`) were directly
or indirectly affected by the change, so a reviewer or the user knows exactly what to test on
real hardware before merging. "Directly affected" means a tool file was touched; "indirectly
affected" means a shared layer the tool depends on changed (HAL port, `pixie/` widget or
screen, `flint/ui/`, `flint/shell/shell_tool.py`, `DeviceCapabilities`, canonical paths, etc.)
even though the tool's own file wasn't edited. If a change is infrastructure-only with no
tool impact (e.g. an ADR, CI config, docs), say so explicitly instead of omitting the list.

## Release flow

```bash
make ship VERSION=1.2.3   # from develop: changelog + version bump/tag + push + release PR to main
```

Breaks down into `make changelog VERSION=1.2.3` (generates release notes via
the `/changelog` skill → `CHANGELOG.md`), `make release VERSION=1.2.3`
(bumps `pyproject.toml`, commits, tags — refuses to run outside `develop`),
then pushing `develop` + the tag (the tag push is what triggers the GitHub
Actions release build) and opening the `develop` → `main` PR. See
[docs/releasing.md](docs/releasing.md) for the full flow.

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
- [docs/i18n.md](docs/i18n.md) — translating strings, adding a language, migrating a file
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
- **Translations are a gate, not a follow-up.** Any change that adds, edits or removes user-visible text must wrap it in `tr()`, run `make i18n-sync`, and translate the new `.po` entries in the same PR (tool names, protocols and CLI terms: `msgstr` = `msgid`). `i18n-check` in `make lint` rejects untranslated new strings. Use the `i18n-sync` skill. ([docs/i18n.md](docs/i18n.md))
- **ShellTool subclasses must override `_build_argv`, not `_start_run`.** Copy-pasting `_start_run` silently bypasses `process_runner` injection and breaks integration tests. `OutputScreen` and `RichOutputScreen` own their footers — tools must not add a second `render_key_hints` call on top. (ADR-0011)
- **Key assignment (ADR-0022):** `OK` = primary action (every screen must stay operable with `OK` + `ESC` + arrows); `ESC` (`BACK`) always exits/cancels; `TAB` only moves focus between fields (also: Shift on the virtual keyboard, a gameplay key in games) — every other action, including mode/sort/view toggles, goes to a slot; secondary actions go to the action slots `KEY1`→`KEY5` (number keys 4–8), left to right by importance, no gaps, at most 5. A screen draws **either** the positional action bar (`render_action_bar`, when it binds any slot) **or** the text hint footer (`render_key_hints`, physical key names: `OK`, `ESC`, `TAB`) — never both. Action-bar labels must fit 48 px (`tests/test_action_bar_labels.py`). A tool hosting a text field must implement `is_text_editing()` (`tests/test_text_editing_contract.py`).
- **`img` in `render()` always carries logical dimensions (320×170).** Use `img.width`/`img.height` for layout. Never call raw PIL ops (`tobytes`, `getpixel`, `putpixel`, direct array access) on `img` — pass through `draw.*` or use the safe overlay pattern: `img.paste(rgba_overlay, (0,0), rgba_overlay)`. Never `img.paste(rgb_image)` without a mask — that replaces the entire canvas and blurs all prior ScaledDraw content. (ADR-0013)

## AI agent working style

- Act as a skeptical senior architect. Find problems before validating ideas. Challenge decisions when there is evidence of a real problem. Keep scope honest — premature complexity is the main risk.
- When planning: written plan only, no code, no file modifications unless explicitly requested.
- When implementing: code must pass `make lint` and `make test`. Do not add abstractions without a current consumer. Do not modify the tool contract for infrastructure reasons.
- When something about the target hardware is unknown: say so explicitly. Do not fill hardware gaps with assumptions.
- Reproduce a reported bug before proposing a fix.

## Delegating to a cheaper model

When the `model-delegate` skill is available, follow it. It is not part of this
repo; if it is not installed, work as usual and read only the line ranges you
need. Worker model and channel belong in your own agent config, not here.

flint-specific rules, on top of the skill:

- **Never delegate** device captures or loot (handshakes, NFC dumps), or work on
  threading, HAL behavior, or hardware that is unknown.
- Delegated code meets the same `make lint` and `make test` bar.

## Task guides

Step-by-step guides for recurring tasks live in `.claude/skills/<name>/SKILL.md`.
They are plain Markdown: if your agent does not load skills, read the file
before starting the matching task.

| Guide | Use when |
|---|---|
| `shell-tool-implementation` | Adding or reviewing a shell tool |
| `tool-logic-review` | Reviewing a tool's functional correctness |
| `ui-implementation` | Writing a screen or `render()` method |
| `ui-review` | Auditing a screen against the design system |
| `pixie-screen-authoring` | Adding a screen to `pixie/` |
| `pixie-widget-authoring` | Adding a widget to `pixie/` |
| `i18n-sync` | Adding, editing or removing user-visible text |
| `nexmon-release-sync` | Bumping the pinned nexmon firmware release |

Porting a feature from ESP32Marauder, Bruce or Raspyjack: use the
`port-to-flint` skill (personal, not in this repo) or the `/port` command if
present locally. See
[docs/contributing.md](docs/contributing.md#developer-tooling-port-command).

## ADRs

Consult `adr/INDEX.md` before architectural decisions, library choices, infrastructure changes, or anything with lasting impact. Record new decisions there as an ADR instead of only in a commit message or PR description.
When available, use the `adr-reader` skill to load only the relevant ADR context and `adr-writer` to record a new one.
