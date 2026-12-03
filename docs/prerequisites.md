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
sudo apt install python3-pip python3-venv python3-evdev aircrack-ng python3-scapy alsa-utils
```

`alsa-utils` provides the `aplay` binary used by `sound_beep()`/`sound_notify()` (HAL audio port) —
the package name differs from the binary name, so `apt install aplay` fails with "Unable to locate
package".

### RPi 3B+ with Waveshare 2.13" V4 e-ink display

Additional packages:

```bash
pip3 install --break-system-packages spidev RPi.GPIO
```

Enable SPI (required — not active on a fresh OS image):

```bash
sudo raspi-config nonint do_spi 0
# Reboot for the change to take effect
sudo reboot
```

Verify after reboot:

```bash
ls /dev/spidev0.0   # must exist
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
