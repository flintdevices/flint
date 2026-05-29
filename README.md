<div align="center">
  <img src="docs/flint_logo.png" alt="Flint" width="320" />
  <h1>Flint | Offensive Security Firmware</h1>
</div>

Offensive security firmware for the M5Stack CardputerZero, written in Python.
Pure Python stack with a pygame emulator for development and a framebuffer/evdev runtime for hardware targets.

## Quick start

```bash
git clone https://github.com/flintdevices/flint
cd flint
make setup
make run        # opens pygame emulator window
```

## Targets

| Target | Command | Description |
|--------|---------|-------------|
| Emulator | `make run` | pygame window, mock HAL |
| CardputerZero | `make run-real` | framebuffer + evdev |
| RPi 3B | `make run-real` | same as CardputerZero |
| Deploy | `make deploy HOST=pi@<ip>` | rsync + systemctl restart |

## APPLaunch integration

To register flint in the APPLaunch launcher on the device, run the install script once:

```bash
sudo bash scripts/install.sh
```

This copies the project to `/usr/share/flint/`, installs Python dependencies, and places `flint.desktop` in `/usr/share/APPLaunch/applications/` so flint appears in the APPLaunch menu.

The launcher calls `run.sh` with `FLINT_TARGET=cardputer`, which uses the framebuffer + evdev stack. The pygame emulator (`make run`) is for local development only and does not go through APPLaunch.

## Tools

| Tool | Category | Description |
|------|----------|-------------|
| `dummy` | System | Reference tool skeleton |
| `wifi_scan` | WiFi | Scan nearby access points |
| `wifi_deauth` | WiFi | Deauth attack (requires monitor mode) |
| `web_server` | System | Start the asyncio web UI server |
| `ping` | Network | Ping a host (ShellTool) |
| `traceroute` | Network | Traceroute to a host (ShellTool) |

## ShellTool — adding Linux CLI tools

`ShellTool` is a base class that wraps any Linux CLI utility in a D-pad-navigable UI automatically. Parameters are declared in a YAML file; the framework provides the param-editing and scrollable output screens.

```python
from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool

@flint_tool
class PingTool(ShellTool):
    id = "ping"
    tool_yaml = "tools/net/ping.yaml"
```

To generate a YAML skeleton from a tool's `--help`:

```bash
python tools/scripts/gen_yaml.py ping
```

## Layer overview

| Layer | Module | Responsibility |
|-------|--------|----------------|
| Display | `flint/display/` | PIL Image → framebuffer or pygame; color/font tokens only |
| Input | `flint/input/` | evdev TCA8418, pygame keyboard, WebSocket |
| UI | `flint/ui/` | widget library, screens, focus management, key hints |
| Shell | `flint/shell/` | menu↔tool state machine (no UI components) |
| HAL | `flint/hal/` | Wi-Fi, BT, IR, storage, system, device capabilities |
| Core | `flint/core/` | tool contract, registry, context |
| Web | `flint/web/` | asyncio HTTP + WebSocket server |
| Tools | `tools/` | one class per tool, discovered by registry |

## UI components

Tools have access to a ready-made widget library under `flint/ui/`:

| Component | Import | Description |
|-----------|--------|-------------|
| `render_key_hints` | `flint.ui.key_hints` | Consistent footer hint bar |
| `FocusRing` | `flint.ui.focus` | Focus state for multi-element forms |
| `Button` | `flint.ui.widgets` | Focusable activatable element |
| `TextInput` | `flint.ui.widgets` | Labeled text field, keyboard-adaptive |
| `SelectField` | `flint.ui.widgets` | LEFT/RIGHT enum picker |
| `Modal` | `flint.ui.widgets` | Confirmation overlay |
| `ParamScreen` | `flint.ui.screens` | Form with multiple fields and RUN button |
| `OutputScreen` | `flint.ui.screens` | Scrollable subprocess output |

Device capabilities (keyboard presence, screen size) are available via `ctx.capabilities`.

## Adding tools

```python
from flint.core.tool import flint_tool
from PIL import ImageDraw, Image

@flint_tool
class MyTool:
    id = "my_tool"          # [a-z0-9_], max 32 chars
    name = "My Tool"
    category = "System"
    icon = None

    def init(self, ctx): pass
    def deinit(self, ctx): pass
    def render(self, draw, img): pass
    def on_key(self, ctx, key): pass   # UP/DOWN/LEFT/RIGHT/OK/KEY1-5/BACK
```

See [docs/tool-development.md](docs/tool-development.md) for the full guide.

## Docs

- [Architecture](docs/architecture.md) — threading model, design decisions
- [Prerequisites](docs/prerequisites.md) — platform setup
- [Tool development](docs/tool-development.md) — step-by-step guide
- [Contributing](docs/contributing.md) — PR process
