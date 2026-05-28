# flint-py

Offensive security firmware for the M5Stack CardputerZero, written in Python.
Port of the flint C/LVGL project. Same tool contract, same HAL abstraction, different stack.

## Development commands

```bash
make setup      # create venv, install deps, verify pygame
make run        # emulator mode (pygame window, mock HAL)
make run-real   # CardputerZero or RPi 3B (requires hardware)
make test       # pytest, no hardware needed
make lint       # ruff + mypy
make deploy HOST=pi@<ip>  # rsync + restart
```

## Layer table

| Layer    | Module               | Responsibility |
|----------|---------------------|----------------|
| Display  | `flint/display/`    | PIL Image → framebuffer or pygame |
| Input    | `flint/input/`      | evdev TCA8418, pygame keyboard, WebSocket |
| Shell    | `flint/shell/`      | menu↔tool state machine |
| HAL      | `flint/hal/`        | Wi-Fi, BT, IR, storage, system |
| Core     | `flint/core/`       | tool contract, registry, context |
| Web      | `flint/web/`        | asyncio HTTP + WebSocket server |
| Tools    | `tools/`            | one class per tool, discovered by registry |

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

## Docs

- [docs/architecture.md](docs/architecture.md) — threading model, layer decisions
- [docs/prerequisites.md](docs/prerequisites.md) — setup per platform
- [docs/tool-development.md](docs/tool-development.md) — step-by-step tool guide
- [docs/contributing.md](docs/contributing.md) — PR process, code style

## Documentation language

All documentation must be written in English. This applies to all files under `docs/`, inline comments, docstrings, commit messages, and any other written artifacts in the repository.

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
