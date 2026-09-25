# Re-base RF / NFC / LoRa real HALs onto the Cap-Bus foundation — design spec (Sub-project 3 of 3)

- **Date:** 2026-09-25
- **Status:** Draft for review
- **Audience:** flint engineers (reviewers + implementers)
- **Depends on:** SP1 (`2026-09-25-cap-bus-hal-design.md`) — the Cap-Bus adapters; SP2 (`2026-09-25-cap-zero-profile-design.md`) — `ctx.profile` wiring (delivered).
- **This is the sub-project that makes the caps actually work.**

> **Scope note (2026-09-25):** SP2 delivered only the `ctx.profile` wiring. The profile pieces that have no consumer until this sub-project were moved here (see Goal 0 below): the correct **Zero pin values**, the new **cap descriptor fields** on `RfPins`/`NfcPins`/`LoraPins` (`spi_dev`/`spi_mode`/`spi_speed_hz`, `power_strategy`, `overlay`, `ext5v`, PI4IOE `i2c_bus`/`i2c_addr`), and the **settings-form typing fix** (`HwSettingsBase._build_rows` must keep the External editable set to numeric pins and render descriptor/strategy fields read-only). Values and field definitions per SP2 §3.2–§3.4 and SP1 Appendix A.

---

## 1. Background & problem

`RealRfHAL` / `RealNfcHAL` / `RealLoraHAL` (`flint/hal/real/`) were written against assumptions that do not match the cap hardware (see SP1 §1):
- They open `spidev(spi_bus=0, spi_dev=0)` — the **display** — and use **`RPi.GPIO`** with Adv-column pins.
- They have **no power-enable** (the cap's 3.3 V rail is gated by GPIO26 / EXT5V), **no overlay** step (NFC needs `spidev0.2`), and **no antenna switch** (LoRa PI4IOE).

Result: the radio HALs cannot function on the Zero cap. SP3 re-bases their **transport + bring-up** onto the SP1 Cap-Bus foundation and ports the **chip register sequences** from the vendor apps, while keeping HAL methods as hardware primitives (per the layer-isolation rule).

## 2. Goals / non-goals

### Goals
0. **Land the profile data moved from SP2** (prerequisite for the re-base): correct the Zero pin values in `CARDPUTER_PROFILE`, add the cap descriptor fields to the pin dataclasses (default/`None` for other boards so existing construction stays valid), and fix the settings-form typing. Each with tests; emulator-only.
1. Route `RealRfHAL` (CC1101), `RealNfcHAL` (ST25R3916), `RealLoraHAL` (SX1262) through SP1:
   - `CapSpiResolver` (descriptor from the SP2 profile) for the spidev path (+ overlay when required and privileged).
   - `CapPowerStrategy` (selected by the SP2 profile) for bring-up/teardown (GPIO26+EXT5V / PI4IOE / EXT5V-only).
   - `LinuxGpio` (libgpiod v2) for CS/IRQ/GDO/RST/BUSY lines.
2. Port the chip register/command sequences from the vendor apps (`~/git/Cap-CC1101-SubG-Chat`, `~/git/Cap-CC1101-NFC`, `~/git/Cap-LoRa-1262`) — replacing the current placeholder sequences.
3. Retire the `RPi.GPIO` + `spi_dev=0` paths from these HALs. Confine any remaining low-level imports to the SP1 adapters.
4. Keep HAL methods as hardware primitives; session/dedup/filtering stays in the tool layer.

### Non-goals
- New tools or UI (the existing RF Scan / NFC Scan / LoRa tools consume the same HAL ports).
- NDEF/RadioLib-equivalent higher stacks beyond what the current HAL methods expose.
- Retiring `RpiSpiGpio` for non-cap consumers (e-ink display etc. keep it until separately migrated).

## 3. Design

### 3.1 Transport bring-up (shared shape)
Each real HAL's `_ensure_hw()` becomes, in order:
1. `power = make_power_strategy(profile.power_strategy)`; `power.enable(deadline)`.
2. `dev = CapSpiResolver(descriptor).resolve()` — returns the spidev path (loads overlay only if required + privileged; else a structured "needs setup" error).
3. Open spidev at `profile.spi_mode` / `spi_speed_hz`.
4. `gpio = LinuxGpio("/dev/gpiochip0")`; request the control lines from the profile (GDO0/RF_SW0 for CC1101; IRQ for NFC; IRQ/BUSY/RST for LoRa).
5. Teardown mirrors this; `power.disable(preserve_shared_bus=True)` retains POWER_EN/EXT5V because the cap shares `spi0` with the LCD.

All blocking bring-up runs off the main thread (the `init()` < 16 ms rule is a tool-layer concern; HAL calls already run in tool worker threads).

### 3.2 Per-chip specifics (from vendor code)
- **CC1101 (RF):** **`/dev/spidev0.2` via the `spi0-spidev2-gpio22` overlay** (CS=GPIO22), mode 0, 500 kHz; `GDO0=line 15`, `RF_SW0=line 14`; power = `pinctrl 14/15 a5` + `26 op dh` + GPIO26 + EXT5V. **Corrected 2026-09-25 (see SP1 correction):** the vendor *source* says spidev0.1 but the installed *binary* uses spidev0.2, so RF needs the overlay (privileged sudoers) and is **not** plug-and-play as `pi`. A naive `spidev` read returns all-0x00 — port the vendor CC1101 driver's exact power-on **reset/CS sequence** from `Cap-CC1101-SubG-Chat` (the class behind `CC1101Radio::begin`/`chipVersion`), not just the register table, and validate VERSION on device.
- **ST25R3916 (NFC):** `/dev/spidev0.2`, mode 1, kernel CS2=GPIO22, `IRQ≈line 23`. Requires the `spi0-spidev2-gpio22` overlay → `CapSpiResolver` returns a "needs privileged setup" error when absent and non-root (installer path, per SP1 §6). Port the ST25R3916 driver / ISO14443A/B / ISO15693 sequences from `Cap-CC1101-NFC/src/nfc/`.
- **SX1262 (LoRa):** `/dev/spidev0.1`, mode 0; `IRQ/DIO1=23`, `RST=26`, `BUSY=22`; PI4IOE5V6408 (`/dev/i2c-1`, `0x43`) antenna switch via `LoraPower`. Port the SX1262 command sequences (already partially present in `RealLoraHAL`) and validate against `Cap-LoRa-1262`.

### 3.3 Import hygiene
- After the re-base, `flint/hal/real/{rf,nfc,lora}.py` import **only** the SP1 adapters — not `spidev` / `RPi.GPIO` / `smbus2` directly. Low-level imports live in `linux_gpio.py`, `cap_spi.py`, `ext5v.py`, and the PI4IOE driver module.
- Optionally tighten the SP1 import-linter contract to also forbid these imports in `flint.hal.real` **except** the adapter modules (allow-list), once the re-base removes the direct imports.

## 4. Testing
- **Mock-first:** the existing `MockRfHAL` / `MockNfcHAL` / `MockLoraHAL` keep the emulator/tests hardware-free; extend them if the port adds methods.
- Unit tests assert the HALs call the SP1 adapters with the profile-derived descriptor/strategy (against SP1 mocks), and that teardown preserves the shared-bus power.
- Real-hardware validation (manual, on device) per milestone — especially the **bus-contention** check (SP1 §6 residual risk): run RF/NFC/LoRa while the display refreshes; confirm no lockups.
- `make lint && make test` green.

## 5. Milestones (ordered by risk / privilege)
> **Revised 2026-09-25:** RF is no longer the lowest-risk milestone — the CC1101 needs the spidev0.2 overlay (privileged) and a faithful vendor-driver reset/CS port. Re-evaluate ordering: **LoRa** (spidev0.1, no overlay) may be the cheapest first slice once its cap can be validated. The key first step of any RF/NFC milestone is getting a valid VERSION/chip-id read on device by porting the vendor driver's reset sequence.

1. **CC1101 (RF)** — needs `spidev0.2` overlay + faithful vendor CC1101 driver reset/CS port; validate VERSION on device.
2. **LoRa (SX1262)** — `spidev0.1` + PI4IOE antenna switch; validate `LoraPower`/PI4IOE.
3. **NFC (ST25R3916)** — highest friction: needs `spidev0.2` overlay + privileged setup; land the installer/packaging step alongside.

## 6. Risks / open items
- **Bus contention** with the display on the shared `spi0` — the main residual hardware risk; only provable on device (SP1 §6).
- **NFC privilege/packaging** — the overlay setup (config.txt or sudoers) must ship before NFC is usable as `pi`; coordinate with the packaging follow-up.
- **RPi.GPIO 0.7.2 on kernel 6.18** — legacy; the re-base removes reliance on it for caps. Non-cap consumers (e-ink) are out of scope here.
- **Vendor sequence fidelity** — port register sequences faithfully; keep them in the HAL (primitives), not the tools.

## 7. Execution mapping
Runs through `port-to-flint` Phase 2 (HAL) per chip, mock-first with RED→GREEN gates, in the milestone order above. Phase 3 (tools) is **not** needed — the existing RF/NFC/LoRa tools already target the HAL ports; "Onboard" selection (wired in SP2) makes them use the real cap. Ends on green `make lint && make test` plus on-device validation per milestone.
