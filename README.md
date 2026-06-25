<div align="center">
  <img src="docs/flint_logo.png" alt="Flint" width="320" />
  <h1>Flint | Security Research Firmware</h1>
</div>

Security research firmware for the M5Stack CardputerZero, written in Python.
Intended for authorized security testing, penetration testing on networks you own or have explicit written permission to test, and educational research.
Pure Python stack with a pygame emulator for development and a framebuffer/evdev runtime for hardware targets.

> **Legal notice:** Use of the tools in this firmware on networks or devices without explicit authorization from the owner is illegal in most jurisdictions. This project is intended solely for legitimate security research, authorized penetration testing, and educational purposes.

## Installation

### Monitor mode prerequisite

Many WiFi tools (deauth, handshake capture, probe scan, etc.) require monitor
mode. The onboard chip does not support it natively — install one of the
following before using those tools:

**Option A — nexmon (no extra hardware)**

Installs a patched firmware + DKMS kernel driver. Toggleable from within Flint
at **WiFi › Settings › Monitor Setup**. While active, `wlan0` cannot connect
to networks.

> **Risk:** replaces the firmware binary. If install fails, `wlan0` stops
> working until restored. Have a wired connection (eth0) ready before running.

| Device | Chip | Kernel | Status |
|--------|------|--------|--------|
| CardputerZero / RPi 3B / Pi Zero W | BCM43430A1 | ≤ 6.6 | ✅ supported |
| RPi 3B+ / RPi 4 | BCM43455c0 | 6.18 | ✅ supported (via flintdevices fork) |
| CardputerZero / RPi 3B | BCM43430A1 | 6.18 | 🔜 coming soon |

```bash
# Prerequisites: eth0 active, ~200 MB free
sudo apt install -y git iw tcpdump
git clone https://github.com/flintdevices/nexmon-install.git
cd nexmon-install && sudo bash install.sh && sudo reboot
```

Verify after reboot:
```bash
sudo ip link set wlan0 down && sudo iw dev wlan0 set type monitor && sudo ip link set wlan0 up
sudo tcpdump -i wlan0 -c 5 -e   # expect frames with synthetic MACs + [|llc]
```

**Option B — USB WiFi dongle (recommended)**

No firmware changes. Native WiFi stays functional in parallel. Plug in and
Flint detects it automatically. Supported adapters: MT7612U, AR9271.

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
make run        # opens pygame emulator window
```

## Running flint

### From source (development)

| Command | Description |
|---------|-------------|
| `make run` | Emulator — pygame window, mock HAL |
| `make run-web` | Emulator — headless, web UI at `http://localhost:8080` |
| `make run-real` | CardputerZero or RPi 3B — framebuffer + evdev |
| `make deploy HOST=pi@<ip>` | Deploy via rsync and restart |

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
| `FLINT_WEB_PORT` | `8080` | Port for the web UI |
| `FLINT_HEADLESS` | `0` | Set to `1` to suppress the pygame/framebuffer window |
| `FLINT_TARGET` | `cardputer` | `cardputer`, `emulator`, or `flipperone` |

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
| `sigmon` | Signal strength monitor |
| `wifi_manager` | WiFi connection manager |
| `airmon_ng` | Toggle monitor mode (airmon-ng) |
| `airodump_ng` | Capture packets (airodump-ng) |
| `aireplay_ng` | Inject packets (aireplay-ng) |
| `kismet` | Wireless network detector (Kismet) |
| `bettercap` | Network attack framework (bettercap) |
| `iw` | Wireless interface control (iw) |
| `nmcli` | NetworkManager CLI (nmcli) |
| `wavemon` | Wireless signal monitor (wavemon) |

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
| `anomaly_detector` | Network traffic anomaly detection |

### Bluetooth

| Tool | Description |
|------|-------------|
| `bluetoothctl` | Interactive Bluetooth controller |
| `btmon` | Bluetooth packet monitor |
| `bleah` | BLE scanner and enumerator |
| `gatttool` | GATT attribute reader/writer |
| `ubertooth` | Ubertooth One BLE sniffer |

### IR

| Tool | Description |
|------|-------------|
| `tvbgone` | Broadcast TV power-off IR signals |

### System

| Tool | Description |
|------|-------------|
| `sysmon` | CPU, memory and system monitor |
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
| `StatCard` | `flint.ui.widgets` | Label + value card |
| `StatsGrid` | `flint.ui.widgets` | 2×2 grid of StatCards |
| `Sparkline` | `flint.ui.widgets` | Minimal line mini-chart |
| `LineChart` | `flint.ui.widgets` | Full line chart with axes |
| `ScrollableTable` | `flint.ui.widgets` | Tabular data with scroll |
| `StringEditor` | `flint.ui.widgets` | In-place string editor |
| `ParamScreen` | `flint.ui.screens` | Form with multiple fields and RUN button |
| `OutputScreen` | `flint.ui.screens` | Scrollable subprocess output |
| `RichOutputScreen` | `flint.ui.screens` | Multi-page widget layout for structured output |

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
