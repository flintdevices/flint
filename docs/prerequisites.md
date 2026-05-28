# Prerequisites

## Development (any Linux / macOS)

### Ubuntu / Debian
```bash
sudo apt install python3.11 python3-pip python3-venv libsdl2-dev
```

### macOS
```bash
brew install python@3.11 sdl2
```

### Windows (WSL2)
```bash
# Inside WSL2 Ubuntu:
sudo apt install python3.11 python3-pip python3-venv libsdl2-dev
# Note: pygame display may not work in WSL2 without VcXsrv/WSLg
```

## Deploy on device (CardputerZero / RPi 3B)
```bash
sudo apt install python3-pip python3-venv python3-evdev aircrack-ng python3-scapy
```

## Verify setup
```bash
make setup   # runs all checks and prints OK / WARN for each component
```
