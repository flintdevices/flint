<div align="center">
  <img src="docs/flint_logo.png" alt="Flint" width="320" />
  <h1>Flint | Security Research Firmware</h1>

  [![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)
  [![CI](https://github.com/flintdevices/flint/actions/workflows/ci.yml/badge.svg)](https://github.com/flintdevices/flint/actions/workflows/ci.yml)
</div>

Security research firmware for the M5Stack CardputerZero, written in Python.
Intended for authorized security testing, penetration testing on networks you own or have explicit written permission to test, and educational research.
Pure Python stack with a pygame emulator for development and a framebuffer/evdev runtime for hardware targets.

> **Legal notice:** Use of the tools in this firmware on networks or devices without explicit authorization from the owner is illegal in most jurisdictions. This project is intended solely for legitimate security research, authorized penetration testing, and educational purposes.

## Installation

### Monitor mode prerequisite

Many WiFi tools (deauth, handshake capture, probe scan, etc.) require monitor
mode. The onboard chip does not support it natively — connect a USB WiFi
dongle before using those tools. No firmware changes: native WiFi stays
functional in parallel on the onboard chip. Flint detects the dongle
automatically. Supported adapters: MT7612U, AR9271.

---

### On the device (CardputerZero / RPi 3B)

Download the latest `.deb` from the [Releases](https://github.com/flintdevices/flint/releases) page.
Choose the package that matches your device architecture:

| Device | Architecture | Package |
|--------|-------------|---------|
| CardputerZero | arm64 | `flint_<version>_arm64.deb` |
| RPi 3B (32-bit OS) | armhf | `flint_<version>_armhf.deb` |
| RPi 3B (64-bit OS) | arm64 | `flint_<version>_arm64.deb` |

Not sure which to use? Run `dpkg --print-architecture` on the device.

Install with `apt` so dependencies are resolved automatically:

```bash
wget https://github.com/flintdevices/flint/releases/latest/download/flint_<version>_<arch>.deb
sudo apt install ./flint_<version>_<arch>.deb
```

If `apt` reports unmet dependencies, install them first and retry:

```bash
sudo apt --fix-broken install
sudo apt install ./flint_<version>_<arch>.deb
```

After installation, flint is available at `/usr/local/bin/flint` and, if APPLaunch is present, it is automatically registered in the launcher.

### Known issue: keyboard not working after install

The default M5Stack OS image does not add the user to the `input` group. Without it, `evdev` cannot read the keyboard and flint will appear unresponsive to key presses. Fix it once:

```bash
sudo usermod -aG input $USER
# Log out and back in (or reboot) for the change to take effect.
```

### Uninstalling

```bash
sudo dpkg -r flint
```

This removes the binary and the APPLaunch desktop entry. Configuration files under `/etc/flint/` (if any) are kept. To purge everything:

```bash
sudo dpkg -P flint
```

### From source

```bash
git clone https://github.com/flintdevices/flint
cd flint
make setup
make run-real
```

---

## Quick start (emulator)

```bash
git clone https://github.com/flintdevices/flint
cd flint
make setup
make run        # opens the pygame emulator window (mock HAL)
```

## Running flint

### From source (development)

| Command | Description |
|---------|-------------|
| `make run` | Emulator — pygame window, mock HAL, web UI at `http://localhost:8080` |
| `make run-no-mock` | Emulator — pygame window, real HAL, web UI enabled |
| `make run-real` | CardputerZero or RPi 3B — framebuffer + evdev |
| `make deploy HOST=pi@<ip>` | Deploy via rsync and restart |
| `make run-dev HOST=pi@<ip>` | Sync the working tree to `/tmp/flint-dev` on the device and run it there |

### After installing the `.deb`

```bash
flint                                        # normal — display + evdev
FLINT_WEB=1 flint                            # + web UI at :8080
FLINT_WEB=1 FLINT_HEADLESS=1 flint          # headless (RPi without display)
FLINT_WEB=1 FLINT_WEB_PORT=9090 flint       # custom port
```

| Variable | Default | Effect |
|----------|---------|--------|
| `FLINT_WEB` | `0` | Set to `1` to start the WebSocket/HTTP server |
| `FLINT_WEB_PORT` | `8080` | Default port for the web UI (a port saved in the Web Server tool takes precedence) |
| `FLINT_HEADLESS` | `0` | Set to `1` to suppress the pygame/framebuffer window |
| `FLINT_TARGET` | `cardputer` (installed wrapper) / `emulator` (from source) | `cardputer`, `emulator`, `flipperone`, `rpi3b`, `rpi3b-eink` |

## APPLaunch integration

When installed via `.deb`, the `postinst` script automatically places `flint.desktop` in `/usr/share/APPLaunch/applications/` if APPLaunch is present on the device. No manual step required.

The launcher invokes `/usr/local/bin/flint` with `FLINT_TARGET=cardputer`, which uses the framebuffer + evdev stack. The pygame emulator (`make run`) is for local development only and does not go through APPLaunch.

If flint does not appear in APPLaunch, run it directly from the terminal:

```bash
flint
```

## Tools

### WiFi

| Tool | Description |
|------|-------------|
| `monitor_mode` | Switch a Wi-Fi adapter between managed and monitor mode |
| `wifi_scan` | Scan nearby access points |
| `wifi_deauth` | Deauth attack (requires monitor mode) |
| `beacon_spam` | Flood the air with fake SSIDs |
| `beacon_monitor` | Monitor beacon frames passively |
| `evil_twin` | Rogue AP with captive portal |
| `evil_portal` | Captive portal server |
| `evil_twin_detect` | Detect rogue APs on the network |
| `karma` | Karma attack — respond to all probe requests |
| `handshake_capture` | Capture WPA handshakes |
| `pmkid_capture` | Capture PMKID without client deauth |
| `wpa_crack` | Crack WPA handshake with wordlist |
| `probe_scan` | Sniff probe requests from nearby devices |
| `station_scan` | Enumerate connected clients |
| `packet_monitor` | Live packet counter by type |
| `mac_tracker` | Track devices by MAC address |
| `multissid_tracker` | Track devices across multiple SSIDs |
| `eapol_inject` | Inject EAPOL frames |
| `pwnagotchi` | Detect nearby Pwnagotchi devices |
| `device_finder` | Find a Wi-Fi device by proximity (beep + signal meter) |
| `wifi_manager` | WiFi connection manager |
| `airodump_ng` | Capture packets (airodump-ng) |
| `aireplay_ng` | Inject packets (aireplay-ng) |
| `kismet` | Wireless network detector (Kismet) |
| `bettercap` | Network attack framework (bettercap) |
| `iw` | Wireless interface control (iw) |
| `nmcli` | NetworkManager CLI (nmcli) |
| `wavemon` | Wireless signal monitor (wavemon) |
| `wps_attack` | WPS attack |
| `human_detector` | Detect human presence from Wi-Fi signal |
| `nexmon` | Manage the nexmon firmware for the onboard chip |
| `nexmon_monitor` | Passive sniffing on the onboard chip via nexmon (sniff-only, no injection) |

### Network

| Tool | Description |
|------|-------------|
| `ping` | Ping a host |
| `fping` | Ping multiple hosts in parallel |
| `traceroute` | Traceroute to a host |
| `tracepath` | Tracepath to a host |
| `mtr` | Combined ping + traceroute (mtr) |
| `nmap` | Port scanner and service detector |
| `masscan` | High-speed TCP port scanner |
| `arp_scan` | ARP host discovery |
| `avahi_browse` | mDNS/DNS-SD service discovery |
| `nbtscan` | NetBIOS name scanner |
| `dig` | DNS lookup (dig) |
| `nslookup` | DNS lookup (nslookup) |
| `whois` | WHOIS query |
| `wget` | HTTP file download |
| `curl` | HTTP client (curl) |
| `nc` | Netcat — TCP/UDP Swiss army knife |
| `socat` | Multipurpose relay (socat) |
| `dns_spoof` | DNS spoofing with local HTTP server |
| `cctv_scanner` | Scan for open CCTV/IP cameras |
| `msfvenom` | Payload generator (msfvenom) |
| `payload_gen` | Payload generator |
| `anomaly_detector` | Network traffic anomaly detection |

### Bluetooth

| Tool | Description |
|------|-------------|
| `bluetoothctl` | Interactive Bluetooth controller |
| `btmon` | Bluetooth packet monitor |
| `bleah` | BLE scanner and enumerator |
| `gatttool` | GATT attribute reader/writer |
| `ubertooth` | Ubertooth One BLE sniffer |
| `ble_spam` | BLE advertisement spam |
| `findmy_beacon` | FindMy beacon |

### IR

| Tool | Description |
|------|-------------|
| `tvbgone` | Broadcast TV power-off IR signals |
| `ir_remote` | Universal remotes (TVs, projectors, ACs, fans, LEDs…), saved `.ir` remotes, and learning new ones. one-key download of the Flipper-IRDB (thousands of ready-made remotes) |

### RF (Sub-GHz / 2.4 GHz)

| Tool | Description |
|------|-------------|
| `subghz` | Read, read RAW, save and replay Sub-GHz signals (with frequency hopping) |
| `subghz_wardriving` | Sub-GHz wardriving |
| `rf_scan` | Scan for active frequencies |
| `rf_spectrum` | Spectrum analyzer for a band |
| `rf_signal_gen` | Signal generator |
| `rf_bruteforce` | Fixed-code RF bruteforce |
| `psa_bruteforce` | PSA bruteforce |
| `timing_tuner` | Timing tuner |
| `nrf24_mousejack` | MouseJack (nRF24) |
| `rf_settings` | RF hardware settings |

### NFC

| Tool | Description |
|------|-------------|
| `nfc` | Read, save, write and emulate NFC tags |
| `nfc_apdu` | APDU shell for ISO-DEP cards |
| `emv_read` | Read EMV card data |
| `nfc_settings` | NFC hardware settings |

### LoRa, GPS and BadKB

| Tool | Description |
|------|-------------|
| `lora_radio` | LoRa radio |
| `gps_info` | GPS fix and satellite info |
| `badkb` | BadKB (HID keystroke injection) |
| `codegotchi` | CodeGotchi companion |

Each of these also has a `*_settings` tool for pin/source configuration.

### System

| Tool | Description |
|------|-------------|
| `sysmon` | CPU, memory and system monitor |
| `file_manager` | Browse and manage files |
| `web_server` | Start the asyncio web UI server |
| `settings` | Device settings |
| `about` | Firmware version and device info |
| `dummy` | Reference tool skeleton |

### JS Interpreter

| Tool | Description |
|------|-------------|
| `js_runner` | Run JavaScript snippets on-device |

### Games

| Tool | Description |
|------|-------------|
| `snake` | Snake |
| `pong` | Pong |
| `tetris` | Tetris |

## ShellTool — adding Linux CLI tools

`ShellTool` is a base class that wraps any Linux CLI utility in a D-pad-navigable UI automatically. Parameters are declared in a YAML file; the framework provides the param-editing and scrollable output screens.

```python
from flint.shell.shell_tool import ShellTool
from flint.core.tool import flint_tool

@flint_tool
class PingTool(ShellTool):
    id = "ping"
    tool_yaml = "tools/net/shell_tools/ping.yaml"
```

To generate a YAML skeleton from a tool's `--help`:

```bash
python tools/scripts/gen_yaml.py ping
```

Override `_build_argv` to customise the command line — never `_start_run`.

## Layer overview

| Layer | Module | Responsibility |
|-------|--------|----------------|
| Display | `flint/display/` | PIL Image → framebuffer or pygame; color/font tokens only |
| Input | `flint/input/` | evdev TCA8418, pygame keyboard, WebSocket |
| UI kit | `pixie/` | standalone widget/screen kit (Pillow only, zero `flint.*` imports) |
| UI | `flint/ui/` | adapter wiring flint's HAL/context into pixie |
| Shell | `flint/shell/` | menu↔tool state machine (no UI components) |
| HAL | `flint/hal/` | Wi-Fi, BT, IR, storage, system, device capabilities |
| Core | `flint/core/` | tool contract, registry, context |
| Web | `flint/web/` | asyncio HTTP + WebSocket server |
| Tools | `tools/` | one class per tool, discovered by registry |

## UI components

Widgets and screens live in the standalone [`pixie/`](pixie/README.md) kit; `flint/ui/` only adapts it to flint. Tools import them directly:

```python
from pixie.widgets import Button, TextInput, SelectField, Modal, Canvas
from pixie.screens.param_screen import ParamScreen
from pixie.screens.output_screen import OutputScreen
from flint.ui.key_hints import render_key_hints, render_action_bar
```

| Group | Components |
|-------|------------|
| Forms and input | `Button`, `TextInput`, `SelectField`, `ToggleSwitch`, `StringEditor`, `Modal`, `ContextMenu`, `ButtonPad`, `FocusRing` |
| Data display | `StatCard`, `StatsGrid`, `InfoPanel`, `ScrollableTable`, `Sparkline`, `LineChart`, `PieChart`, `StepHistogram` |
| Radio / signal visuals | `SignalMeter`, `SpectrumBars`, `FreqDial`, `PulseTrain`, `RadarPulse`, `ProgressBar`, `StepTracker` |
| Screens | `FormScreenBase`, `ParamScreen`, `OutputScreen`, `RichOutputScreen`, `CarouselScreen`, `DetailScreen`, `ListMenuScreen`, `FileBrowserScreen`, `VirtualKeyboardScreen`, `WarningScreen` |
| Footers | `render_action_bar` (positional, keys 4–8) or `render_key_hints` (text) — one per screen, never both |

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
    def on_key(self, ctx, key): pass   # UP/DOWN/LEFT/RIGHT/OK/TAB/KEY1-5 (keys 4–8)/BACK (HELP is handled by the shell)
```

See [docs/tool-development.md](docs/tool-development.md) for the full guide.

## Docs

- [Architecture](docs/architecture.md) — threading model, design decisions
- [Design system](docs/design-system.md) — visual identity, tokens, layout rules
- [flint-cli](docs/flint-cli.md) — drive tools from the command line
- [Releasing](docs/releasing.md) — release process
- [ADRs](adr/INDEX.md) — architecture decision records
- [Prerequisites](docs/prerequisites.md) — platform setup
- [Tool development](docs/tool-development.md) — step-by-step guide
- [Contributing](CONTRIBUTING.md) — PR process, full guide at [docs/contributing.md](docs/contributing.md)
- [Code of Conduct](CODE_OF_CONDUCT.md)
- [Security policy](SECURITY.md) — reporting a vulnerability
- [AGENTS.md](AGENTS.md) — architecture/rules reference for AI coding agents
- [License](LICENSE) — GPL-3.0
