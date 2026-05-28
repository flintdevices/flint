# flint-py

Offensive security firmware for the M5Stack CardputerZero, written in Python.
Port of the [flint C/LVGL project](https://github.com/your-org/flint). Same tool contract, same HAL abstraction, pure Python stack.

## Quick start

```bash
git clone https://github.com/your-org/flint-py
cd flint-py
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

## Tools

| Tool | Category | Description |
|------|----------|-------------|
| `dummy` | System | Reference tool |
| `wifi_scan` | WiFi | Scan nearby access points |
| `wifi_deauth` | WiFi | Deauth attack (requires monitor mode) |
| `web_server` | System | Start the web UI |

## Adding tools

See [docs/tool-development.md](docs/tool-development.md).

## Docs

- [Architecture](docs/architecture.md) — threading model, design decisions
- [Prerequisites](docs/prerequisites.md) — platform setup
- [Tool development](docs/tool-development.md) — step-by-step guide
- [Contributing](docs/contributing.md) — PR process
