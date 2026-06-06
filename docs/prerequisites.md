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

### Keyboard input permissions

The default OS image does not add the user to the `input` group, which prevents `evdev` from reading the keyboard at runtime. Add the user and re-login:

```bash
sudo usermod -aG input $USER
# Then log out and back in (or reboot) for the group change to take effect.
```

Without this, the keyboard will appear to do nothing when flint is running on the device. This affects the stock M5Stack OS image — worth reporting upstream to M5 so it ships fixed by default.

## Verify setup
```bash
make setup   # runs all checks and prints OK / WARN for each component
```
