# CardputerZero — Device Tree Overlays

Source repository: [m5stack/m5stack-linux-dtoverlays](https://github.com/m5stack/m5stack-linux-dtoverlays)

The CardputerZero runs Debian on a BCM2835-compatible SoC (Raspberry Pi CM). Hardware peripherals are configured at boot via Device Tree Overlays (`.dtbo`) — compiled binary patches that extend the base Device Tree without recompiling the kernel.

---

## Boot configuration — `config.txt`

Location on device: `/boot/firmware/config.txt`  
Source: [`firmware/CardputerZero/config.txt`](https://github.com/m5stack/m5stack-linux-dtoverlays/blob/main/firmware/CardputerZero/config.txt)

```ini
# Core interfaces
dtparam=i2c_arm=on
dtparam=i2s=on
dtparam=spi=on

# Display: ST7789V 320×170 via fbtft (SPI0, CS0)
dtoverlay=fbtft,spi0-0,st7789v,width=170,height=320,speed=40000000,fps=30,dc_pin=25,rotate=90

# Audio: BCM built-in (fallback, not used for ES8389)
dtparam=audio=on

# Camera: IMX219 (disabled by default via camera_auto_detect=0)
camera_auto_detect=0
dtoverlay=imx219

# GPU / DRM
dtoverlay=vc4-kms-v3d
max_framebuffers=2
disable_fw_kms_setup=1

# System
arm_64bit=1
disable_overscan=1
arm_boost=1

# CM5 USB
[cm5]
dtoverlay=dwc2,dr_mode=host

# Main CardputerZero overlay (all peripherals)
[all]
dtoverlay=cardputerzero-overlay
```

---

## Main overlay — `cardputerzero-overlay.dts`

Source: [`modules/CardputerZero/cardputerzero-overlay.dts`](https://github.com/m5stack/m5stack-linux-dtoverlays/blob/main/modules/CardputerZero/cardputerzero-overlay.dts)  
Compiled binary: [`firmware/CardputerZero/overlays/cardputerzero-overlay.dtbo`](https://github.com/m5stack/m5stack-linux-dtoverlays/blob/main/firmware/CardputerZero/overlays/cardputerzero-overlay.dtbo)

A single overlay that configures all onboard peripherals in six fragments.

### fragment@0 — I2S audio clock

```dts
target = <&i2s_clk_producer>;
__overlay__ { status = "okay"; };
```

Enables the I2S clock producer required by the ES8389 audio codec.

---

### fragment@1 — GPIO pin assignments

```dts
target = <&gpio>;
```

| Pin group | GPIOs | Direction | Purpose |
|-----------|-------|-----------|---------|
| `st7789v_pins` | GPIO25 | output | Display Data/Command (DC) line |
| `tca8418_pins` | GPIO27 | input | Keyboard interrupt (IRQ, active-low) |
| `tca8418_pins` | GPIO17, GPIO16 | output | Keyboard table-select, caps-lock (commented out — delegated to m5ioe1) |
| `spk_en_pins` | GPIO24 | output | Speaker amplifier enable |
| `cam_en_pins` | GPIO16 | output | Camera power enable |

> GPIO17 and GPIO16 for keyboard control are currently delegated to the m5ioe1 IO expander (`m5ioe1` pins 8 and 7).

---

### fragment@2 — I2C1 devices

```dts
target = <&i2c1>;
```

All onboard I2C devices on bus 1:

| Device | Address | Driver | Function |
|--------|---------|--------|----------|
| `m5ioe1` | `0x4F` | `m5stack,m5ioe1` | IO expander: 16 GPIO + 4 PWM channels |
| `es8390` | `0x10` | `everest,es8390` | Audio codec (I2S DAC/ADC) |
| `hpamp` | `0x60` | `ti,tpa6130a2` | Headphone amplifier |
| `rx8130` | `0x32` | `epson,rx8130` | Real-time clock |
| IMU | `0x68` | `bosch,bmi270` | 6-axis IMU (accel + gyro) |
| `tca8418` | `0x34` | `m5stack,tca8418c` | Keyboard controller (5 rows × 10 cols) |

#### TCA8418 keyboard matrix

The keyboard controller exposes three keymaps selectable at runtime:

| Keymap | Activated by | Notable mappings |
|--------|--------------|-----------------|
| `linux,keymap` (default) | — | Standard QWERTY, Ctrl, Alt, Shift, Space |
| `linux,keymap1` (Fn layer) | Fn key | Arrow keys (Left/Right/Up/Down), F13–F24, media keys |
| `linux,keymap2` (Sym layer) | Sym key | F1–F12, Delete, PageUp, PageDown, Home, Insert |

The Shift/CapsLock key (`row=0x04 col=0x01`) is dual-function: single press → `KEY_LEFTSHIFT`, double press → `KEY_CAPSLOCK`.

---

### fragment@3 — Root-level nodes

```dts
target-path = "/";
```

Nodes injected at the device tree root:

| Node | Type | Details |
|------|------|---------|
| `es8390_mclk` | `fixed-clock` | 12.288 MHz master clock for ES8389 |
| `backlight_power` | `regulator-fixed` | 3.3 V supply for backlight circuit |
| `hpamp_regulator` | `regulator-fixed` | 3.3 V supply for headphone amplifier |
| `backlight_pwm` | `m5stack,pwm-backlight` | PWM backlight via m5ioe1 channel 3 |
| `sound` | `simple-audio-card` | I2S card: ES8389 codec + headphone jack + mic jack |

#### Backlight PWM

- Driver: `m5stack,pwm-backlight`
- PWM source: `m5ioe1` channel 3, period 2 ms (500 Hz)
- 101 brightness levels (0–2,000,000 ns duty cycle, step 20,000 ns)
- Default level: 75 (≈ 1,500,000 ns / 75% duty)

#### Audio routing

```
ES8389 codec  →  I2S (BCM i2s_clk_producer)
ES8389 HPOL/HPOR  →  Headphone Jack
Mic Jack  →  ES8389 INPUT1 / INPUT2
```

---

### fragment@4 — SPI0 display

```dts
target = <&spi0>;
```

SPI0 is configured with three chip selects:

| CS | GPIO | Device |
|----|------|--------|
| CS0 | GPIO8 | ST7789V display |
| CS1 | GPIO7 | (reserved) |
| CS2 | GPIO22 | (reserved / spidev optional) |

ST7789V driver parameters:

| Parameter | Value |
|-----------|-------|
| Compatible | `sitronix,st7789v_m5stack` |
| SPI speed | 50 MHz |
| DC GPIO | GPIO25 |
| Resolution | 170 × 320 px |
| Rotation | 90° |
| Target FPS | 60 |
| RAM offset | X=0, Y=35 |

> The `fbtft` overlay in `config.txt` and this fragment both target the same ST7789V. The `fbtft` line is the legacy path; `st7789v_m5stack` in this fragment is the custom M5Stack driver.

---

### fragment@5 — Disable default spidev

```dts
target = <&spidev0>;
__overlay__ { status = "disabled"; };
```

Disables the kernel's default `/dev/spidev0.0` to avoid conflicts with the ST7789V driver taking CS0.

---

## Optional overlays (not loaded by default)

These are available but not listed in `config.txt`. Add to `config.txt` to activate.

### `spk-gpio24-high-overlay.dts`

Source: [`modules/CardputerZero/spk-gpio24-high-overlay.dts`](https://github.com/m5stack/m5stack-linux-dtoverlays/blob/main/modules/CardputerZero/spk-gpio24-high-overlay.dts)

Forces GPIO24 high at boot (speaker amplifier enable). Use when the speaker is not being enabled automatically by the audio driver.

```ini
# config.txt
dtoverlay=spk-gpio24-high
```

---

### `camera-py12-high-overlay.dts` / `camera-gpio16-high-overlay.dts`

Sources:
- [`modules/CardputerZero/camera-py12-high-overlay.dts`](https://github.com/m5stack/m5stack-linux-dtoverlays/blob/main/modules/CardputerZero/camera-py12-high-overlay.dts)
- [`modules/CardputerZero/camera-gpio16-high-overlay.dts`](https://github.com/m5stack/m5stack-linux-dtoverlays/blob/main/modules/CardputerZero/camera-gpio16-high-overlay.dts)

Forces GPIO16 high at boot (camera power enable). Pair with `dtoverlay=imx219` in `config.txt`.

```ini
# config.txt
dtoverlay=camera-gpio16-high
dtoverlay=imx219
```

---

### `spi0-spidev2-gpio22-overlay.dts`

Source: [`modules/CardputerZero/spi0-spidev2-gpio22-overlay.dts`](https://github.com/m5stack/m5stack-linux-dtoverlays/blob/main/modules/CardputerZero/spi0-spidev2-gpio22-overlay.dts)

Exposes SPI0 CS2 (GPIO22) as `/dev/spidev0.2` at 20 MHz. Useful for attaching external SPI peripherals (e.g., CC1101, LoRa) via the expansion port.

```ini
# config.txt
dtoverlay=spi0-spidev2-gpio22
```

---

## What is not covered by overlays

The following peripherals are **not** configured via any overlay in this repo and require custom work:

| Peripheral | Status | Notes |
|------------|--------|-------|
| IR TX (GPIO12) | Missing | Requires `pwm-ir-tx` overlay; GPIO12 is a hardware PWM pin on BCM |
| IR RX (GPIO13) | Missing | Requires `gpio-ir` overlay; GPIO13 available |
| Backlight (PY32IO16 path) | N/A | Backlight is via `m5ioe1` PWM, not PY32IO16 on this hardware revision |

To add IR support, append to `config.txt`:

```ini
dtoverlay=pwm-ir-tx,gpio_pin=12
dtoverlay=gpio-ir,gpio_pin=13
```

These are standard Raspberry Pi overlays available in `/boot/firmware/overlays/`.

---

## Rebuilding an overlay from source

```bash
# Install compiler
sudo apt install device-tree-compiler

# Compile .dts → .dtbo
dtc -@ -I dts -O dtb -o cardputerzero-overlay.dtbo cardputerzero-overlay.dts

# Deploy
sudo cp cardputerzero-overlay.dtbo /boot/firmware/overlays/
sudo reboot
```
