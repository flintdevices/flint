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
