# CardputerZero Hardware Reference

Schematic reference for the M5Stack CardputerZero (RPI.CM0 baseboard).  
Source: `CardputerZero-Schematics.pdf` (8 pages).

---

## Table of Contents

- [Compute Module — Raspberry Pi CM0](#compute-module--raspberry-pi-cm0)
- [Power System](#power-system)
- [PIO Expander — M5IOE1 (PY32)](#pio-expander--m5ioe1-py32)
- [Display — ST7789](#display--st7789)
- [MicroSD](#microsd)
- [USB Hub — GL852G](#usb-hub--gl852g)
- [Ethernet — SR9900A](#ethernet--sr9900a)
- [Keyboard — TCA8418](#keyboard--tca8418)
- [Audio System](#audio-system)
- [Camera — IMX219](#camera--imx219)
- [HDMI Output](#hdmi-output)
- [Grove Port](#grove-port)
- [HAT Port](#hat-port)
- [USB Ports](#usb-ports)
- [I²C Bus Summary](#i²c-bus-summary)
- [SPI Bus Summary](#spi-bus-summary)
- [Complete GPIO / PIO Pin Index](#complete-gpio--pio-pin-index)
- [HAL Implementation Status](#hal-implementation-status)

---

## Compute Module — Raspberry Pi CM0

132-pin connector (U7A / U7B). Key signal assignments:

| CM0 Pin | Signal name used in schematics |
|---------|-------------------------------|
| PIN101 | G23 |
| PIN102 | G22 |
| PIN104 | G27 → `G27_KB_INT` |
| PIN105 | G18 → `G18_IIS_BLCK` |
| PIN107 | G17 |
| PIN108 | G15 → `G15_UART_RXD` |
| PIN110 | G14 → `G14_UART_TXD` |
| PIN111 | G4 → `G4_I2C/UART_SW` |
| PIN113 | G3 → `G3_I2C1_SCL` |
| PIN114 | G2 → `G2_I2C1_SDA` |
| PIN116 | WiFi_ON |
| PIN117 | BT_ON |
| PIN118 | Status_LED |
| PIN119 | CM0_3V3 |
| PIN120 | VREF_GPIO |
| PIN121 | nRPIBOOT |
| PIN123–132 | SD (SD0–SD3, CMD, CLK) |
| PIN73 | G21 → `G21_IIS_DOUT` |
| PIN74 | G20 → `G20_IIS_DIN` |
| PIN76 | G26 |
| PIN77 | G16 |
| PIN79 | G19 → `G19_IIS_LRCK` |
| PIN80 | G13 |
| PIN82 | G12 |
| PIN83 | G6 |
| PIN85 | G5 |
| PIN89 | G7 → `G7_SPI0_CS1` |
| PIN91 | G8 → `G8_SPI0_CS0` |
| PIN92 | G11 → `G11_SPI0_CLK` |
| PIN94 | G25 → `G25_LCD_DC` |
| PIN95 | G9 → `G9_SPI0_MISO` |
| PIN97 | G10 → `G10_SPI0_MOSI` |
| PIN40–63 | CAMERA (MIPI CSI, I²C0: SDA0/SCL0, CAM_GPIO) |
| PIN1–16 | DSI |
| PIN17–33 | HDMI |
| PIN34–39 | USB 2.0 |

Power pins: `CM0_5V` on PIN67/68; `CM0_3V3` on PIN119; `CM0_1V8` on PIN64/65.

---

## Power System

### Input sources

| Source | Notes |
|--------|-------|
| USB-C RIGHT (USBC_R) | 5 V input only — charging, no data |
| USB-C LEFT (USBC_L) | Full-featured USB-C (data + power) |
| External HAT port (EXT_5VIN) | **Warning:** do not power via USBC_R and EXT_5VIN simultaneously |
| Battery (2000 mAh, internal) | Via CHG-IC IP2316 |

### Charging IC — IP2316 (U1)

| Signal | GPIO |
|--------|------|
| SDA | G2 |
| SCL | G3 |
| BAT sense shunt | R3 = 0.01 Ω / 1% |

### Battery Fuel Gauge — BQ27220 (U2)

Part: `BQ27220YZFR`. I²C address: `0x55`.

| Signal | GPIO |
|--------|------|
| SDA | G2 |
| SCL | G3 |
| GPOUT | R14 (NC by default) |
| NTC thermistor | 10 K-NTC on JP1 |

### DC-DC / LDO Rails

| Component | Input | Output rail | Notes |
|-----------|-------|-------------|-------|
| SY7088 (DC/DC, U — page 1) | VBUS | 5V BUS / `VSYS_5V` | |
| JW5712 (DC/DC) | 5V BUS | SYS 3V3 / `VSYS_3V3` | |
| SSP7615-33 (LDO, U16) | VSYS_CM0 | `AU_3V3` | Audio supply |
| SSP7615-33 (LDO, U24) | VSYS_5V | `CAM_3V3` | Camera supply |
| AW35112 (U26) | USBC_R | `USBC_R_5V` | Right USB-C pass-through |

`VSYS_CM0` is fused via F1 (SMD0805-075) before reaching CM0 5 V pins.

### Power Switch

SW1 (K3-1280S-K1) — `PWR_SW`: press to power on. Controlled by MOSFET Q2 (2N7002KT).

### USB Switch — FSW7227 (U6, U22, U30)

Three instances:
- **U6** — main USBC_L / HUB USB switch (`USB_SW` control signal)
- **U22** — Grove 5 V switch (`GROVE_5V`)
- **U30** — HAT port switch (`PYG1_HAT_SW`)

---

## PIO Expander — M5IOE1 (PY32) — U11

IC: `M5IOE1`. I²C address: `0x4F`. SDA/SCL shared with main I²C bus.

| PY32 Pin | Net name | Function |
|----------|----------|----------|
| PYG1 | `PYG1_HAT_SW` | HAT port power switch (FSW7227 U30) |
| PYG2 | `PYG2_5V_ADC` / `PYG2_ADC1` | ADC — 5V bus monitor |
| PYG3 | `PYG3_KB_RST` | TCA8418 keyboard reset |
| PYG4 | `PYG4_USB_DET` / `PYG4_ADC2` | ADC — USB-C detect |
| PYG5 | `PYG5_LCD_RST` / `PYG5_CM05V_ADC` | Display RST / ADC CM0 5V monitor |
| PYG6 | `PYG6_HUB_RST` | USB Hub GL852G reset |
| PYG8 | `PYG8_KEY_LED1` / `PYG8_PWM2` | Keyboard LED 1 (white, LED5) |
| PYG9 | `PYG9_KEY_LED2` / `PYG9_PWM1` | Keyboard LED 2 (white, LED6) |
| PYG10 | `PYG10_BL_PWM` / `PYG10_PWM4` | Backlight PWM |
| PYG11 | `PYG11_PWM3` | (PWM3 — unassigned in current build) |
| PYG12 | `PYG12_SWD` | SWD data (debug) |
| PYG13 | `PYG13_SWC` | SWD clock (debug) |
| PYG14 | `PYG14_VSYS_EN` | System power enable |

`PY32_RST` driven by R44/R52 pull-up circuit.

---

## Display — ST7789

1.9" IPS-LCD, 320 × 170 px. Power rail: `LCD_3V3` (from `VSYS_3V3` via ferrite FB3).

| Signal | CM0 GPIO | Notes |
|--------|----------|-------|
| CS | G8 | `G8_SPI0_CS0` |
| SCK | G11 | `G11_SPI0_CLK` |
| MOSI | G10 | `G10_SPI0_MOSI` |
| DC | G25 | `G25_LCD_DC` |
| RST | PYG5 | `PYG5_LCD_RST` — via PY32 |
| BL (backlight) | PYG10 | `PYG10_BL_PWM` — PWM via PY32 |

Backlight MOSFET: Q10 (2N7002KT), gate driven by PYG10 through R61.

> **HAL note:** Backlight is behind PY32 I²C — not a direct GPIO. Requires PY32 PWM write.

---

## MicroSD

Slot: U12 (MicroSD, SPI mode). Power rail: `SD_3V3` (from `VSYS_3V3`).

| Signal | CM0 GPIO |
|--------|----------|
| CLK | G11 (SPI0_CLK — shared with LCD) |
| MOSI | G10 (SPI0_MOSI — shared) |
| MISO | G9 (`G9_SPI0_MISO`) |
| CS | G7 (`G7_SPI0_CS1`) |
| DAT0–DAT3 | SD_DAT0–3 (CM0 SD controller, PIN123–132) |

SD signals are ESD-protected via DR4 / DR5 (ESD0524P) and series resistors RP1/RP2 (47 K).

---

## USB Hub — GL852G (U13)

4-port USB 2.0 hub. Crystal X2 (24 MHz). Power: `VSYS_3V3`.

| Hub port | Connected to |
|----------|-------------|
| Port 0 (D+/D-) | CM0 USB 2.0 (HUB_USBD_P/N) |
| Port 1 | SR9900A Ethernet |
| Port 2 | USB-A downstream |
| Port 3 | USB-C LEFT (USBC2) |
| Port 4 | EXT HAT USB |

Reset: `PYG6_HUB_RST` (via PY32).

---

## Ethernet — SR9900A (U10)

USB-to-100M LAN. Connected to GL852G hub port 1.  
Crystal X1 (25 MHz, XL7EL89CKI-111YLC-25M).

| Signal | Notes |
|--------|-------|
| MDI+/−[0] | RJ45 TX (via HR961160C magnetics J3) |
| MDI+/−[1] | RJ45 RX |
| LED0 / LED1 | `LAN_LED0`, `LAN_LED1` |
| GPIO (pin 14) | `PYG2_5V_ADC` / address-set |
| RSET (pin 24) | R41 = 2.49 K |

Power: `VDD33` (3.3 V) and `VDD12` (1.2 V, regulated internally).  
ESD protection on RJ45 lines: DR11 / DR12 (ESD5311).

---

## Keyboard — TCA8418 (U14)

Key-matrix controller. I²C address: `0x34`. Interrupt: `G27_KB_INT`.

| Signal | GPIO |
|--------|------|
| INT# | G27 |
| SDA | G2 |
| SCL | G3 |
| RST (via PY32) | PYG3 |

Matrix dimensions: **5 rows × 10 columns** (ROW0–ROW4, COL0–COL9) = up to 50 keys.

Row/column sense resistors: 22 Ω series on each line (R67–R78).

Keyboard LEDs (page 6):

| LED | PY32 pin | Series resistor |
|-----|----------|-----------------|
| LED5 (white) | PYG8 (`KEY_LED1`) | R62 = 5.1 K |
| LED6 (white) | PYG9 (`KEY_LED2`) | R63 = 5.1 K |

---

## Audio System

### Power rail

`AU_3V3` supplied by LDO SSP7615-33 (U16) from `VSYS_CM0`.  
Additional LDO LMA3729T (U15) for analog section (AGND isolated from DGND).

### Audio Codec — ES8389 (U18)

| Signal | CM0 GPIO |
|--------|----------|
| MCLK | `ES_IIS_MLCK` (from G19/G18 area — see schematic net) |
| LRCK | G19 (`G19_IIS_LRCK`) |
| BCLK | G18 (`G18_IIS_BLCK`) |
| DOUT (DAC) | G21 (`G21_IIS_DOUT`) |
| DIN (ADC) | G20 (`G20_IIS_DIN`) |
| SDA | G2 |
| SCL | G3 |
| AU_EN | G24 (`G24_SPK_EN` net shared) |

Codec outputs: `ES_LOUT_P/N`, `ES_ROUT_P/N` (differential) → TPA6130 headphone amp.  
Line-in routed to 3.5 mm jack (CON1, PJ-342).

> **Note (schematic):** "Supports DAC output only; does not support MIC input."

### Speaker Amplifier — AW8737A (U19)

| Signal | Notes |
|--------|-------|
| INP/INN | From ES8389 output |
| SPK_P / SPK_N | 1 W speaker |
| SPK_EN (SHDN) | `AW_SPK_EN` — gated by G24 |
| Power | `VSYS_IN` → `VSYS_5V` |

### Headphone Amplifier — TPA6130A2 (U20)

I²C address: `0x60`.

| Signal | Notes |
|--------|-------|
| LEFTINP/M | From ES_LOUT_P/N via R36/R33 |
| RIGHTINP/M | From ES_ROUT_P/N via R39/R49 |
| HPOUT_L / HPOUT_R | 3.5 mm jack (CON1) |
| SD (shutdown) | `TPA_SPK_EN` |
| SDA / SCL | G2 / G3 |
| Power | `VSYS_IN` |

### Headphone Detection

`HP_DET` signal via R96 (1 MΩ) → SN74LVC1G3157 analog switch (U17).  
When HP inserted: `SPK_EN` goes low, cutting power to speaker PA (AW8737).

### Audio Selector — SN74LVC1G3157 (U17)

Switches audio output between `AUDIO_OUT_P/N` (jack) and internal codec path based on `HP_DET`.

### Speaker power enable

`G24_SPK_EN` controls both `AW_SPK_EN` and `TPA_SPK_EN`.  
`SPK_PWR_EN` drives MOS to connect `SPK_5V` from LDO SSP7615.

---

## Camera — IMX219

MIPI CSI-2 interface via CM0 camera connector (JP6, 22-pin).

| Signal | Source |
|--------|--------|
| CAM_3V3 | LDO SSP7615-33 (U24) from VSYS_5V |
| SDA0 / SCL0 | CM0 I²C0 (camera bus — separate from main I²C1) |
| CAM_GPIO | CM0 PIN44 |
| CAM_EN | G16 (`G16_CAM_EN`) |
| MIPI lanes | CAM_D0–D3 P/N + CAM_C P/N (from CM0 PIN40–63) |

Pull-ups on SDA0/SCL0: R115/R117 = 2.2 K to CAM_3V3.

---

## HDMI Output

HDMI connector J5 (HDMI-001 19P). ESD protection: DR15–DR17 (ESD0524P).

| Signal | CM0 |
|--------|-----|
| HDMI_CK_P/N | CM0 HDMI |
| HDMI_D0–D2 P/N | CM0 HDMI |
| HDMI_HPD | `HDMI_HOTPLUG` |
| HDMI_CEC | CM0 |
| HDMI_SDA / SCL | DDC I²C (R111/R112 = 2.2 K pull-up to HDMI_5V) |
| HDMI_5V | From `VSYS_5V` via D52 (DSK34) |

---

## Grove Port

Connector PORT.X (X0/X1/GND/GROVE_5V).

| Pin | Signal | Function |
|-----|--------|----------|
| X0 | `G15_UART_RXD` / `G3_I2C1_SCL` | UART RX or I²C SCL |
| X1 | `G14_UART_TXD` / `G2_I2C1_SDA` | UART TX or I²C SDA |
| GROVE_5V | Via FSW7227 U22 | Max 0.5 A |
| GND | — | — |

Function select: `G4_I2C/UART_SW` (CM0 G4) — `H` = I²C1, `L` = UART.  
Grove enable: `G17_GROVE_EN` (CM0 G17).  
Pull-ups on X0/X1: R109/R110 = 1 K.

---

## HAT Port

40-pin expansion header. Power controlled by PYG1 (FSW7227 U30).

| Signal | Notes |
|--------|-------|
| HAT_P0 / HAT_P1 | Data lines (GPIO26, GPIO23 via U30) |
| HAT_I2C1_SDA / SCL | G2/G3 |
| HAT_SPI0_CLK / MOSI / MISO / CS1 | SPI0 bus |
| G14_UART_TXD / G15_UART_RXD | UART |
| EXT_5VOUT | Output only — do not back-feed |
| EXT_5VIN | **Warning:** do not use simultaneously with USBC_R |
| VSYS_3V3 / AU_3V3 / CAM_3V3 | Regulated rails |
| GND / EGND | — |

HAT port USB via GL852G port 4 (`GL_USB4_D_P/N`), switched by U30.  
`G5_HAT_5VOUT_EN` (CM0 G5) enables EXT_5VOUT.

---

## USB Ports

| Port | Connector | Notes |
|------|-----------|-------|
| USB-A | USBA1 (U-A-39WD-W-1) | From GL852G port 2; 5 V from `USB_5V`; ESD: DR8/DR9 |
| USB-C LEFT | J4 (USB_C) | Full-featured; CC1/CC2 via R107/R108 = 56 K; ESD: DR13/DR14 |
| USB-C RIGHT | — | 5 V input only; via AW35112 (U26) |

Combined current limit for USB-A + USB-C LEFT: **1 A**.

## USB Host/Slave switch

A physical toggle switch on the **left side** of the device selects the role
of the single CM0 dwc2 USB controller (confirmed on real hardware,
2026-12-07 — not documented in the schematic-derived sections above, only in
the official M5Stack docs at <https://docs.m5stack.com/en/CardputerZero>):

| Switch position | dwc2 routed to | Effect |
|------------------|-----------------|--------|
| **Host** (right) | Internal GL852G hub | USB-A, left USB-C, HAT port, and the onboard Ethernet dongle all work; CM0 acts as a USB host. Status LED: green, on. |
| **Slave** (left) | Right-side USB-C port directly | CM0 acts as a USB **device/gadget** to whatever host is plugged into the right-side USB-C port. The hub and everything behind it (USB-A, left USB-C, HAT, Ethernet) goes offline. |

This is the switch the BadUSB tool (`tools/badusb/`) depends on: it needs the
right-side USB-C port wired directly to the dwc2 controller, which only
happens in Slave position. There is no software override — the role is
selected entirely by this physical switch; `config.txt`'s `dtoverlay=dwc2`
(bare, dual-role) does not pick a side.

Confirmed live: binding a configfs HID gadget while in Host mode left
`/sys/class/udc/*/state` at `not attached` and never disturbed the hub. The
same bind in Slave mode, with a cable in the right-side USB-C port, produced
`state: configured` and a real enumeration on the far end (`dmesg`: `new
device is high-speed`, `new address N`; confirmed in Windows Device Manager
as a new HID keyboard).

---

## I²C Bus Summary

All I²C1 devices share **G2 (SDA) / G3 (SCL)** on CM0.

| Device | Part | Address | Function |
|--------|------|---------|----------|
| IP2316 | U1 | — | Charger IC |
| BQ27220 | U2 | `0x55` | Battery fuel gauge |
| TCA8418 | U14 | `0x34` | Keyboard matrix |
| TPA6130A2 | U20 | `0x60` | Headphone amplifier |
| ES8389 | U18 | `0x10` | Audio codec |
| M5IOE1 (PY32) | U11 | `0x4F` | GPIO expander |

Camera I²C0 (SDA0/SCL0) is a **separate bus** on CM0 — used exclusively by IMX219.

---

## SPI Bus Summary

### SPI0 (internal — display and MicroSD)

Signals: `G8_SPI0_CS0`, `G7_SPI0_CS1`, `G9_SPI0_MISO`, `G10_SPI0_MOSI`, `G11_SPI0_CLK`.

| Device | CS | Notes |
|--------|----|-------|
| ST7789 display | G8 (CS0) | DC on G25; RST via PY32/PYG5 |
| MicroSD | G7 (CS1) | CLK/MOSI/MISO shared with display |

### Cap-Bus SPI (Cap expansion modules)

Signals confirmed from module silkscreen: SCK=**GPIO40**, MOSI=**GPIO14**, MISO=**GPIO39**.

| Device | CS | Notes |
|--------|----|-------|
| CC1101 RF | GPIO5 | Cap-CC1101 module; spi_bus TBD (Cap overlay DTS pending) |
| NFC ST25R3916 | GPIO8 | Co-located on Cap-CC1101 module |
| LoRa SX1262 | GPIO5 | Cap-LoRa-1262 module; same CS position as CC1101 |

> Cap-Bus SPI (GPIO40/GPIO14/GPIO39) is a separate bus from SPI0 (GPIO11/GPIO10/GPIO9). The Linux `spi_bus` and `spi_dev` numbers require the Cap module DTS overlay — not yet available.

---

## Complete GPIO / PIO Pin Index

### CM0 Direct GPIOs

| GPIO | Schematic net | Function |
|------|--------------|----------|
| G2 | `G2_I2C1_SDA` | I²C1 SDA (all devices) |
| G3 | `G3_I2C1_SCL` | I²C1 SCL (all devices) |
| G4 | `G4_I2C/UART_SW` | Grove port function select |
| G5 | `G5_HAT_5VOUT_EN` | HAT 5V output enable |
| G7 | `G7_SPI0_CS1` | MicroSD CS |
| G8 | `G8_SPI0_CS0` | Display CS |
| G9 | `G9_SPI0_MISO` | SPI0 MISO |
| G10 | `G10_SPI0_MOSI` | SPI0 MOSI / Display MOSI |
| G11 | `G11_SPI0_CLK` | SPI0 CLK / Display SCK |
| G12 | `G12_IR_TX` | IR transmitter (pwm-ir-tx, alt4 = PWM0) |
| G13 | `G13_IR_RX` | IR receiver (gpio-ir, pull-up) |
| G14 | `G14_UART_TXD` | UART TX (Grove / HAT) |
| G15 | `G15_UART_RXD` | UART RX (Grove / HAT) |
| G16 | `G16_CAM_EN` | Camera enable |
| G17 | `G17_GROVE_EN` | Grove port enable |
| G18 | `G18_IIS_BLCK` | I²S bit clock |
| G19 | `G19_IIS_LRCK` | I²S LR clock |
| G20 | `G20_IIS_DIN` | I²S data in (ADC) |
| G21 | `G21_IIS_DOUT` | I²S data out (DAC) |
| G22 | `GPIO22` | General purpose |
| G23 | `GPIO23` | General purpose |
| G24 | `G24_SPK_EN` | Speaker amplifier enable |
| G25 | `G25_LCD_DC` | Display D/C |
| G26 | `GPIO26` | General purpose |
| G27 | `G27_KB_INT` | TCA8418 interrupt |

### PY32 PIO Expander Pins (M5IOE1 / U11)

| PY32 pin | Net name | Function |
|----------|----------|----------|
| PYG1 | `PYG1_HAT_SW` | HAT port power switch |
| PYG2 | `PYG2_5V_ADC` | 5V bus ADC monitor |
| PYG3 | `PYG3_KB_RST` | TCA8418 reset |
| PYG4 | `PYG4_USB_DET` | USB-C right detect |
| PYG5 | `PYG5_LCD_RST` | Display RST / CM0 5V ADC |
| PYG6 | `PYG6_HUB_RST` | USB hub reset |
| PYG8 | `PYG8_KEY_LED1` | Keyboard LED 1 (PWM2) |
| PYG9 | `PYG9_KEY_LED2` | Keyboard LED 2 (PWM1) |
| PYG10 | `PYG10_BL_PWM` | Backlight PWM (PWM4) |
| PYG11 | `PYG11_PWM3` | PWM3 (unassigned) |
| PYG12 | `PYG12_SWD` | Debug SWD data |
| PYG13 | `PYG13_SWC` | Debug SWD clock |
| PYG14 | `PYG14_VSYS_EN` | System power enable |

---

## Cap Expansion Modules

M5Stack Cap modules (Cap-CC1101 and Cap-LoRa-1262) attach to the CardputerZero via the Cap-Bus connector. Only one Cap can be installed at a time.

> **Source:** GPIO assignments confirmed from physical module silkscreen markings (Cap-LoRa-1262 and Cap-CC1101 module photos). The Cap-Bus SPI uses **GPIO40 (SCK), GPIO14 (MOSI), GPIO39 (MISO)** — a different SPI bus from SPI0 (G11/G10/G9). The Linux `spi_bus`/`spi_dev` device numbers for this bus require the Cap module DTS overlay to confirm; the overlay is not yet in the flint repo.

### Cap-Bus shared SPI signals

| Signal | CM0 GPIO | Notes |
|--------|----------|-------|
| SCK | GPIO40 | Cap-Bus SPI clock — NOT SPI0 (G11) |
| MOSI | GPIO14 | Cap-Bus SPI MOSI |
| MISO | GPIO39 | Cap-Bus SPI MISO |

### Cap-CC1101 GPIO summary

| Signal | CM0 GPIO | Notes |
|--------|----------|-------|
| CC1101_CS (NSS) | GPIO5 | SPI chip select |
| CC1101_GDO0 | GPIO4 | Interrupt / carrier sense output |
| CC1101_RF_SW0 | GPIO3 | Band select (0→315 MHz, 1→433 MHz, 1+SW1→868/915 MHz) |
| CC1101_RF_SW1 / GDO2 | GPIO6 | Second band switch / CCA output |
| NFC_CS (ST25R3916) | GPIO8 | NFC chip select (on same Cap-CC1101 module) |
| NFC_IRQ (ST25R3916) | GPIO9 | NFC interrupt |
| SCK / MOSI / MISO | GPIO40 / GPIO14 / GPIO39 | Shared Cap-Bus SPI |

### Cap-LoRa-1262 GPIO summary

| Signal | CM0 GPIO | Notes |
|--------|----------|-------|
| SX1262 NSS | GPIO5 | SPI chip select |
| SX1262 RST | GPIO3 | Hardware reset |
| SX1262 DIO1 / IRQ | GPIO4 | Interrupt |
| SX1262 BUSY | GPIO6 | Busy flag |
| SCK / MOSI / MISO | GPIO40 / GPIO14 / GPIO39 | Shared Cap-Bus SPI |
| GPS TX (ATGM336H → CM0) | GPIO15 | CM0 UART RX; GPS sends NMEA sentences here |
| GPS RX (CM0 → ATGM336H) | GPIO13 | CM0 UART TX; for GPS configuration commands |
| PI4IOE SDA (I²C) | GPIO8 | I²C for PI4IOE5V6408 antenna switch; addr=0x43 |
| PI4IOE SCL (I²C) | GPIO9 | I²C bus TBD from Cap overlay DTS |

> **PI4IOE antenna switch:** I²C address `0x43` confirmed from module silkscreen. I²C bus number for GPIO8/GPIO9 is TBD — requires Cap DTS overlay or hardware probe (`i2cdetect`). HAL field `i2c_bus=None` until confirmed.

---

## HAL Implementation Status

| Peripheral | Component | HAL Status | Blocking issue |
|------------|-----------|------------|----------------|
| Display ST7789 | U — SPI0 | ✅ Implemented | DRM layer TBD |
| Backlight | `/sys/class/backlight/backlight/brightness` | ✅ Implemented | `sys_backlight(0–100)` via `m5stack,pwm-backlight` kernel driver sysfs; driver handles PY32/m5ioe1 PWM |
| Display RST | PYG5 via PY32 | ⚠️ Pending | Same PY32 dependency |
| Keyboard TCA8418 | U14 — I²C | ✅ Implemented | — |
| Keyboard LEDs | PYG8/PYG9 via PY32 | ⚠️ Pending | PY32 GPIO write |
| Battery gauge BQ27220 | U2 — I²C 0x55 | ⚠️ Pending | I²C read not implemented |
| Charger IP2316 | U1 — I²C | ⚠️ Pending | — |
| Wi-Fi | CM0 built-in | ✅ Implemented | Monitor mode needs `netdev` group |
| Bluetooth | CM0 built-in | ⚠️ Mock only | — |
| Audio ES8389 | U18 — I²S + I²C | ⚠️ Pending | — |
| Speaker AW8737 | U19 | ⚠️ Pending | Depends on ES8389 + SPK_EN |
| Headphone TPA6130 | U20 — I²C 0x60 | ⚠️ Pending | — |
| Camera IMX219 | MIPI CSI + I²C0 | — | Not in scope |
| Ethernet SR9900A | U10 — USB | — | USB device, no GPIO HAL needed |
| MicroSD | U12 — SPI0/CS1 | ✅ via OS | Handled by kernel driver |
| USB Hub GL852G | U13 | — | Handled by kernel |
| HDMI | CM0 HDMI | — | Handled by kernel / DRM |
| Grove port | FSW7227 + G4 | ⚠️ Pending | Mode switch G4 not implemented |
| HAT port | FSW7227 + PYG1 | ⚠️ Pending | PY32 switch not implemented |
| IR TX | G12 (PWM, func=4) | ⚠️ Pending | `pwm-ir-tx` overlay; GPIO12 alt4 = PWM0 |
| IR RX | G13 (gpio-ir, pull=up) | ⚠️ Pending | `gpio-ir` overlay; GPIO13 |
| NFC ST25R3916 | Cap-Bus/GPIO8(CS),GPIO9(IRQ) | ✅ Partial | Pins confirmed from module silkscreen; spi_bus TBD (Cap DTS overlay pending) |
| LoRa SX1262 | Cap-Bus/GPIO5(NSS),GPIO3(RST),GPIO4(IRQ),GPIO6(BUSY) | ✅ Partial | Pins confirmed; PI4IOE i2c_bus TBD; spi_bus TBD |
| RF CC1101 | Cap-Bus/GPIO5(CS),GPIO3(SW0),GPIO4(GDO0) | ✅ Partial | Pins confirmed from module silkscreen; spi_bus TBD |
