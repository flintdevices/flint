# Waveshare 2.13" V4 E-Ink HAT — Wiring & Configuration for Raspberry Pi 3B+

## Overview

The Waveshare 2.13" V4 is a 250×122 black-and-white e-ink display based on the SSD1680 controller.
It connects to the Raspberry Pi 3B+ via the 40-pin GPIO header using SPI bus 0.

Flint target: `FLINT_TARGET=rpi3b-eink` → `make run-eink`

---

## Pin Wiring

| Waveshare HAT Pin | HAT Label | RPi 3B+ GPIO | Physical Pin |
|-------------------|-----------|--------------|--------------|
| RST               | RST       | GPIO 17      | Pin 11       |
| DC                | DC        | GPIO 25      | Pin 22       |
| CS                | CS        | GPIO  8      | Pin 24 (SPI0 CE0) |
| BUSY              | BUSY      | GPIO 24      | Pin 18       |
| MOSI              | DIN       | GPIO 10      | Pin 19 (SPI0 MOSI) |
| CLK               | CLK       | GPIO 11      | Pin 23 (SPI0 CLK) |
| 3.3V              | 3V3       | 3.3V         | Pin 17       |
| GND               | GND       | GND          | Pin 20       |

> **Note:** The Waveshare HAT plugs directly onto the GPIO header — no individual wiring needed when using the HAT form factor. The table above describes the electrical connections for reference if wiring directly.

---

## RPi 3B+ Configuration

### 1. Enable SPI

```bash
sudo raspi-config
# → Interface Options → SPI → Enable
# Reboot when prompted
```

Verify SPI is active after reboot:

```bash
ls /dev/spi*
# Expected: /dev/spidev0.0  /dev/spidev0.1
```

### 2. Install Python dependencies

```bash
pip install spidev RPi.GPIO
```

Or via the flint venv:

```bash
.venv/bin/pip install spidev RPi.GPIO
```

### 3. Run flint in e-ink mode

```bash
make run-eink
# Expands to: FLINT_TARGET=rpi3b-eink .venv/bin/python -m flint
```

---

## Display Parameters

| Parameter              | Value         |
|------------------------|---------------|
| Controller             | SSD1680       |
| Resolution             | 250 × 122 px  |
| Color depth            | 1-bit (B&W)   |
| Refresh interval       | ~2 s (full)   |
| Partial refresh        | ~0.3 s        |
| `pixel_format`         | `MONO1BIT`    |
| `display_refresh_interval_ms` | 2000  |

---

## Frame Throttling

Flint's `EinkDisplay` backend drops frames that arrive faster than `display_refresh_interval_ms` (2000 ms).
The main loop continues running at 30 FPS; the display absorbs excess frames silently.
This is transparent — no tool code needs to handle the e-ink refresh rate.

---

## Troubleshooting

### Display does not initialize

- Verify SPI is enabled: `ls /dev/spidev0.0`
- Verify `spidev` and `RPi.GPIO` are installed in the active venv
- Check physical connections — BUSY pin (GPIO 24) must be connected or the driver will time out waiting for it to clear

### `TimeoutError: EinkDisplay: BUSY pin did not clear`

The BUSY pin is not connected or the display is not powered.
Check the HAT seating on the GPIO header and confirm the display module is receiving 3.3V.

### Garbled image

The display RAM may be in an unknown state from a previous run.
Power-cycle the Raspberry Pi (do not just restart the software) to trigger a hardware reset via the RST pin.

### Permission denied on `/dev/spidev0.0`

Add your user to the `spi` group:

```bash
sudo usermod -aG spi $USER
# Log out and back in
```

---

## Board Profile

Flint declares the e-ink display via the `rpi3b-eink` board profile:

```
flint/hal/boards/rpi3b_eink.py
```

```python
DeviceCapabilities(
    has_keyboard=True,
    display_width=250,
    display_height=122,
    pixel_format=PixelFormat.MONO1BIT,
    display_refresh_interval_ms=2000,
)
```

The `EinkDisplay` backend lives in `flint/display/eink_display.py`.

---

## Hardware Validation Checklist

After wiring:

- [ ] `ls /dev/spidev0.0` — device exists
- [ ] `make run-eink` — flint starts without errors
- [ ] First frame appears within 3 s of launch
- [ ] Subsequent frames respect the 2 s throttle (no rapid flicker)
- [ ] `BACK` exits to main menu cleanly
- [ ] `make lint && make test` still pass after a hardware session
