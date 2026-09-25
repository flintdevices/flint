# Cap-Bus HAL — design spec (Sub-project 1 of 3)

- **Date:** 2026-09-25
- **Status:** Draft for review
- **Audience:** flint engineers (reviewers + implementers)
- **Scope:** Foundation HAL to make M5Stack Cap accessories work plug-and-play on CardputerZero, reusable across the **Cap CC1101 + NFC** and **Cap LoRa-1262**. This is Sub-project 1 of a decomposed effort; Sub-projects 2 and 3 are summarized at the end and get their own specs.

---

## ⚠️ Correction, superseded 2026-09-25 (SP3 Passo 1 spike)

The correction below (written earlier on 2026-09-25) concluded CC1101 uses `spidev0.2`. That was **wrong** — it was inferred from a log line that only checks/loads the overlay as a shared precondition. Running the installed `M5CardputerZero-Cap-CC1101-SubG-Chat` binary with `SPDLOG_LEVEL=debug` shows the actual radio transport opens **`/dev/spidev0.1`**: `CC1101 backend: opening SPI /dev/spidev0.1 (mode=0, speed=500000 Hz, bits=8, kernel CS=yes)` — matching the vendor **source**, not contradicting it. **CC1101 (RF) is plug-and-play as `pi`** (spidev0.1 is root:spi 664, no overlay/root needed). Only **NFC** needs the `spi0-spidev2-gpio22` overlay (`/dev/spidev0.2`, mode 1 @ 5 MHz, kernel CS2=GPIO22) — and no working passwordless sudoers rule for `dtoverlay` was found on this device; loading it requires the interactive sudo password (or a packaged sudoers rule / static `config.txt` entry, still TBD).

A throwaway Python spike (mirroring both vendor drivers' exact bring-up: pinctrl G14/G15/G26 + GPIO26 + EXT5V, then SRES `0x30` + 150 ms + retry-loop for CC1101; GPIO26+EXT5V + 50 ms settle + register `0x3F` retry-loop for NFC) reproduced **both** chip reads live and got **identical values to the vendor binaries**: CC1101 VERSION=`0x14`, ST25R3916 identity=`0x2A` (type=`0x05`, revision=2). The "naive read returns 0x00" blocker was real but its cause was simpler than assumed: CC1101 needs an **SRES reset strobe** (SPI byte `0x30`) sent before the first register read — not manual CS timing; CS is 100% kernel-managed spidev in both vendor drivers (no GPIO-driven CS anywhere; `cs_gpio=-1`, `reset_gpio=-1` on this cap). NFC needs no reset at all — a plain register read works once power/SPI are up.

The SP1 primitives themselves (LinuxGpio, Ext5vPower, CapSpiResolver, CapPowerStrategy, import contract) are unaffected and were delivered as designed. Full details, including the exact retry counts/timings/register opcodes for both chips: `~/.claude/projects/-home-marivaldo-git-flint/memory/project-cap-cc1101-nfc.md`.

---

## 1. Background & problem

The user wants plug-and-play support on CardputerZero (`FLINT_TARGET=cardputer`) for the M5Stack **Cap CC1101 + NFC** (CC1101 Sub-1GHz + ST25R3916 NFC), and — by the same abstractions — the **Cap LoRa-1262** (SX1262 + PI4IOE5V6408 antenna switch).

Two problems surfaced:

1. **Crash (already fixed, out of scope here).** Opening RF → Settings and pressing a nav key crashed the app on real hardware (`TypeError` from `ToolScreen.is_text_editing` calling a pixie-Screen-signature method with `ctx`). Fixed in commit `fcc9aa8` with a regression test. Documented for context only.

2. **The real HAL does not match the hardware.** flint's `RealRfHAL` / `RealNfcHAL` / `RealLoraHAL` (`flint/hal/real/`) were written against assumptions that do not hold on the actual cap hardware:
   - They open `spidev(spi_bus=0, spi_dev=0)` — which is the **display** (`spi0.0` = ST7789V panel).
   - They use **`RPi.GPIO`** with pin numbers from the **Cardputer-Adv** column, not the Zero column.
   - They have **no power-enable** (the cap's 3.3 V rail is gated), **no SPI overlay** step, and **no antenna-switch** control.

   Consequently the radio HALs cannot function on the Zero cap as written. Making them work is a **port**, not a pin tweak.

### Authoritative reference (facts, not assumptions)

M5Stack ships working example apps (C++/LVGL, libgpiod). Local paths:
`~/git/Cap-CC1101-NFC`, `~/git/Cap-CC1101-SubG-Chat`, `~/git/Cap-LoRa-1262`.

How the two caps actually come up, extracted from their source and READMEs:

| Aspect | Cap CC1101 + NFC | Cap LoRa-1262 |
|---|---|---|
| SPI device | **CC1101 → `/dev/spidev0.1`, mode 0, 500 kHz** (already present); **ST25R3916 (NFC) → `/dev/spidev0.2`, mode 1** (needs overlay) | SX1262 → `/dev/spidev0.1`, mode 0 (probe `0.1`→`0.0`, env `LORA_SPI_DEV`) |
| Runtime DT overlay | **Only NFC** needs one — `dtoverlay -d /boot/firmware/overlays spi0-spidev2-gpio22-overlay` when `spidev0.2` is missing (needs root). Static alternative: `dtoverlay=spi0-spidev2-gpio22-overlay` in `config.txt`. **CC1101 (RF) needs no overlay** (uses `spidev0.1`). | **No** — `spidev0.1` already present |
| Power rail | **GPIO26 POWER_EN** (`pinctrl set 26 op dh` + libgpiod on gpiochip0) **and** EXT5V via `ext_5v_out` LED class | **EXT5V** via `ext_5v_out` LED class (no GPIO26) |
| Antenna / extra control | libgpiod lines on gpiochip0 | **PI4IOE5V6408** I2C expander on `/dev/i2c-1`, addr `0x43` |
| Privilege | runs **as root** (APPLaunch / narrow sudo rule for `gpio` group) | **not root** — group membership + sudo limited to `ext_5v_out/brightness` |
| GPIO backend | **libgpiod** (`/dev/gpiochip0`) | **libgpiod** (`/dev/gpiochip0`) |
| Radio driver | vendor register sequences | RadioLib SX1262 |

Note: `GPIO26` gates the Cap 3.3 V rail *including the CC1101 SPI pins*, and the cap **shares SPI bus `spi0` with the LCD**, so power/enable must be held while the display is live (the vendor code deliberately retains it on shutdown).

### Device facts confirmed on the target (192.168.1.160, kernel 6.18 aarch64)

- `python -c import gpiod` → **libgpiod v2 Python `gpiod` 2.2.0 present** in `/opt/flint/.venv`; `spidev` present; `RPi.GPIO` imports (0.7.2, but legacy).
- `/usr/bin/pinctrl`, `/usr/bin/dtoverlay`, `/usr/bin/gpio{get,set,info}` all present.
- LED classes `ext_5v_out` and `grove_5v_out` present under `/sys/class/leds/`.
- `/dev/gpiochip0` present; `/dev/spidev0.1` present (display is `spi0.0`); `/dev/spidev0.2` **absent** until the cap overlay is loaded.
- No cap overlay loaded by default (`config.txt` has `cardputerzero-v5-overlay` only).

### Current architectural state

- Hardware boundary is the HAL ports (`RfPort` / `NfcPort` / `LoraPort` + `Display` + `Input`). Tools call `ctx.hal.*`; no tool imports a driver. `spidev` / `RPi.GPIO` appear only in `flint/hal/real/{rf,lora,spi_gpio}.py`.
- **import-linter has exactly one contract** (`pixie must not import flint`). The `RpiSpiGpio` docstring claims to be "the single point permitted to import spidev/RPi.GPIO", but `rf.py` and `lora.py` already import them directly — the invariant is convention, not enforced.
- **`FlintContext` has no `profile` attribute**; nothing injects it. `HwSettingsBase._onboard_pins()` therefore always returns `None`, so **"Onboard" never appears** in any hardware settings screen on device. (Latent bug; owned by Sub-project 2.)

---

## 2. Goals / non-goals

### Goals (Sub-project 1)

1. A **generic, reusable Cap-Bus HAL foundation**, living entirely below the HAL ports, that both caps build on:
   - `LinuxGpio` — libgpiod (`gpiod` 2.2.0) adapter over `/dev/gpiochip0`, with a first-class mock.
   - `CapSpiResolver` — resolve a spidev path from a per-cap **descriptor**, optionally loading a DT overlay when the device is missing and privilege allows.
   - `Ext5vPower` — enable/disable the EXT5V rail via the `ext_5v_out` LED class (shared by both caps).
   - `CapPowerStrategy` — pluggable per-cap enable sequence (CC1101/NFC = GPIO26 + EXT5V; LoRa = PI4IOE5V6408; baseline = EXT5V only).
2. **First-class mocks** for every piece; `make test` and the emulator never touch hardware.
3. **Enforced agnosticism**: add an import-linter `forbidden` contract so `tools`, `pixie`, and `shell` cannot import `spidev` / `RPi.GPIO` / `gpiod` / `smbus2`.

### Non-goals (deferred)

- Re-basing `RealRfHAL` / `RealNfcHAL` / `RealLoraHAL` onto the new foundation and the actual chip register sequences → **Sub-project 3**.
- Correcting the Zero pinmap and wiring `ctx.profile` (fixes the "Onboard" bug) → **Sub-project 2**.
- Any tool/UI changes; any new tool.
- Cardputer-Adv / P4 profiles (decision taken: `cardputer` profile == Zero).
- NFC NDEF parsing, RadioLib-equivalent stacks, chat protocols.

---

## 3. Architecture

All new code lives under `flint/hal/` (real adapters in `flint/hal/real/`, mocks in `flint/hal/mock/`). Nothing here is imported by tools, pixie, or shell. These are **adapters/primitives** consumed only by the real sub-HALs (in Sub-project 3) and wired by `assembly.py`.

### 3.1 `LinuxGpio` (libgpiod adapter) + mock

A thin port over `gpiod` 2.2.0 (libgpiod v2 API) for `/dev/gpiochip0`:

- `request_output(offset: int, value: bool)`, `set_value(offset, value)`, `request_input(offset)`, `get_value(offset) -> bool`, `wait_edge(offset, timeout_s) -> bool`, `release(offset)`, `close()`.
- Real: `flint/hal/real/linux_gpio.py` — the only new module allowed to `import gpiod`.
- Mock: `flint/hal/mock/linux_gpio.py` — in-memory line state, deterministic, no I/O. Edge waits return a scripted/immediate result.

Rationale: the caps and kernel 6.18 use libgpiod; `RPi.GPIO` (used by `RpiSpiGpio`) is legacy. `LinuxGpio` becomes the GPIO primitive for cap access. `RpiSpiGpio` is **not** modified in this sub-project (its consumers are re-based in SP3); the two coexist until SP3 retires the `RPi.GPIO` path.

### 3.2 `CapSpiResolver` + mock

Resolves the spidev path a cap should use, from an immutable **descriptor**:

```
CapSpiDescriptor(
    expected_dev: str,           # e.g. "/dev/spidev0.2"
    probe_list: tuple[str, ...], # ordered fallbacks, e.g. ("/dev/spidev0.1", "/dev/spidev0.0")
    env_override: str | None,    # e.g. "LORA_SPI_DEV"
    overlay: CapOverlay | None,  # None => never load an overlay
)
CapOverlay(name: str, dtbo_path: str, overlay_dir: str)
```

Resolution order: env override → `expected_dev` if present → each `probe_list` entry if present → if still missing and `overlay` is set and privilege allows, load it and re-check.

- Overlay load uses `hal.sys_exec(argv)` **only** — `["/usr/bin/timeout", "--signal=KILL", "5s", "/usr/bin/dtoverlay", "-d", overlay_dir, name]`. No shell, no string interpolation. A file lock (`/run/lock/…`) guards concurrent loads (mirrors the vendor code).
- Requires `geteuid()==0`. If not root, resolver returns a clear, structured error advising the static `config.txt` alternative — it does **not** attempt privilege escalation.
- Real: `flint/hal/real/cap_spi.py`. Mock: reports a configurable fake device; never calls `dtoverlay`.

### 3.3 `Ext5vPower` + mock

Enable/disable EXT5V via the `ext_5v_out` LED class:

- `enable()`, `disable()`, `is_enabled() -> bool` reading/writing `/sys/class/leds/ext_5v_out/brightness`.
- Idempotent; if already enabled by the system, leave state unchanged (matches vendor behaviour). Narrow privilege: only that sysfs attribute needs write access (packaging concern, tracked as an open item).
- Real: `flint/hal/real/ext5v.py`. Mock: in-memory boolean.

### 3.4 `CapPowerStrategy` (pluggable) + mocks

A small interface — `enable(deadline)`, `disable(preserve_shared_bus: bool)` — with per-cap implementations:

- `Cc1101NfcPower` — drive **GPIO26 POWER_EN** high (via `LinuxGpio`, and/or `pinctrl set 26 op dh`) **and** `Ext5vPower.enable()`. On disable, retain the rail when the LCD shares the bus (`preserve_shared_bus=True`).
- `LoraPower` — bring up **PI4IOE5V6408** over I2C (`/dev/i2c-1`, addr `0x43`) for the antenna switch, plus `Ext5vPower.enable()`. (I2C access via `smbus2` or an equivalent, confined to this module.)
- `Ext5vOnlyPower` — baseline: just `Ext5vPower.enable()`.

Each strategy is selected by the board profile (Sub-project 2 adds the descriptor/strategy selector to `RfPins`/`NfcPins`/`LoraPins` or a new cap-power field). In Sub-project 1 the strategies exist with mocks and unit tests; they are not yet wired into a live sub-HAL.

### 3.5 Import-linter contract (enforced agnosticism)

Add a `forbidden` contract in `pyproject.toml`:

- Source modules: `tools`, `pixie`, `flint.shell` (and ideally everything except the allow-listed cap-bus adapters).
- Forbidden imports: `spidev`, `RPi.GPIO`, `gpiod`, `smbus2`, `serial`.

This turns the "single point" convention into a build-time guarantee and is a net improvement over today. (The existing direct imports in `rf.py` / `lora.py` are in `flint.hal.real`, which is **not** in the forbidden source set, so the contract passes; SP3 will route them through the adapters.)

---

## 4. Layering & agnosticism (why this stays hardware-agnostic)

- The abstraction boundary remains the HAL ports. Tools keep calling `ctx.hal.rf_*` / `nfc_*` / `lora_*`; they gain no knowledge of spidev/gpio/overlay/PI4IOE.
- The board **profile** is the single legitimate home for hardware specifics (pins, spi descriptor, power strategy). It is consumed only by `assembly.py` → real sub-HALs. Per-board specificity in the profile is the *mechanism* that enables agnosticism, not a violation of it.
- Mocks remain first-class → emulator, flipperone, and `make test` never touch hardware.
- `ctx.profile` (SP2) must be used only for HAL wiring and the read-only settings UI. Tools must not branch on it for behaviour. The one accepted UI touchpoint is `tools/*/*_settings.py` reading the *shape* of the `*Pins` dataclasses to render the config form.
- The new import-linter contract enforces the boundary mechanically.

---

## 5. Testing & gates (per port-to-flint, TDD)

- **Mock-first:** no real sub-HAL is wired until its mock exists and the mock test is green.
- Unit tests per adapter (`tests/test_hal_linux_gpio.py`, `test_hal_cap_spi.py`, `test_hal_ext5v.py`, `test_hal_cap_power.py`): schema/behaviour against the mock; deterministic; no real I/O (keeps `test_init_returns_under_16ms` stable).
- `CapSpiResolver` overlay path is tested by asserting the exact `argv` handed to a fake `sys_exec` (never executes `dtoverlay`), plus the not-root and device-appears/does-not-appear branches.
- import-linter contract verified by `make lint`.
- Gate: `make lint && make test` fully green before Sub-project 1 is considered done.

---

## 6. Hardware survey results (2026-09-25) — resolved vs still open

An on-device survey (192.168.1.160) + a read of the vendor source resolved most unknowns. See Appendix A for the raw facts. Status:

**Resolved:**
1. **Privilege — flint runs as `pi` (uid 1000), non-root, with no passwordless sudo.** So the *runtime* `dtoverlay` branch is **not usable under APPLaunch as-is**, and `pi` cannot edit `/boot/firmware/config.txt` either. Impact: see the revised privilege strategy below.
2. **libgpiod offsets == BCM number** on `gpiochip0` (`line 22 = "GPIO22"`, `line 26 = "GPIO26"`, …). Confirmed lines: CC1101 `GDO0=15`, `RF_SW0=14`, kernel CS; NFC `IRQ≈23` (env `CAP_NFC_IRQ_GPIO`); SX1262 `IRQ=23`, `RST=26`, `BUSY=22`; POWER_EN `=26`. `GPIO26` is **cap-specific** (POWER_EN on CC1101/NFC, SX1262 RST on LoRa) — confirms the pluggable strategy.
3. **SPI modes:** CC1101 = mode 0 @ 500 kHz (spidev0.1); NFC = mode 1 (spidev0.2); SX1262 = mode 0 (spidev0.1).
4. **EXT5V works as `pi`:** `ext_5v_out/brightness` is `root:gpio 664` and `pi ∈ gpio` → writable **without sudo**. `Ext5vPower` needs no elevation.
5. **libgpiod v2 API confirmed** (`request_lines`, `LineSettings`, `LineRequest`) — `LinuxGpio` targets v2.
6. **PI4IOE5V6408:** I2C addr `0x43` on `/dev/i2c-1`, register read/write (WriteFor / WriteReadFor). Port the register map from `~/git/Cap-LoRa-1262/src/driver/PI4IO/`.

**Revised privilege strategy (consequence of #1):**
- **CC1101 (RF) and LoRa are plug-and-play as `pi`** — both use `spidev0.1`, which is already present; EXT5V enables as `pi`. No privileged step.
- **NFC (ST25R3916) needs `spidev0.2`**, which requires the overlay. Since flint is non-root, this needs a **one-time privileged setup owned by packaging**: either the installer appends `dtoverlay=spi0-spidev2-gpio22-overlay` to `config.txt`, or it installs a narrow sudoers rule allowing `dtoverlay` (as the vendor `.deb` does). `CapSpiResolver`'s runtime `dtoverlay` branch stays in the design for the privileged case, but the **primary on-device path is the installer-managed static overlay**. This is the "support both" decision, now grounded.

**Still open (must validate during implementation, not assume):**
1. **Bus contention:** cap shares the single `spi0` master with the ST7789V display (`spi0.0`). Concurrent spidev traffic + display refresh needs live validation (no lockups); the vendor retains POWER_EN specifically because of this. This is the main residual hardware risk.
2. **Exact NFC IRQ default** line (env `CAP_NFC_IRQ_GPIO` default) — confirm the vendor default vs the image's `G23`.
3. **Packaging** of the NFC overlay setup + any EXT5V/sudo rules — deferred to the packaging follow-up, but the SP2/SP3 design must not assume root.

---

## 7. Follow-on sub-projects (separate specs)

- **Sub-project 2 — Zero profile + `ctx.profile` wiring (small, low risk).** Correct `CARDPUTER_PROFILE` to the Zero row; extend `*Pins` (or add a cap-power/spi-descriptor field); inject `profile` into `FlintContext` (fixes the "Onboard" bug). Testable in the emulator.
- **Sub-project 3 — Re-base RF / NFC / LoRa real HALs.** Route `RealRfHAL` / `RealNfcHAL` / `RealLoraHAL` through the Cap-Bus foundation (correct spidev, `LinuxGpio`, power strategy, overlay), retire the `RPi.GPIO` / `spi_dev=0` paths, implement the chip register sequences from the vendor apps. Tools then target the real cap; "Onboard" selection = plug-and-play.

---

## 8. Execution mapping

Sub-project 1 runs through `port-to-flint` Phase 2 (HAL) only (no tool/Phase 3):
`LinuxGpio` → `Ext5vPower` → `CapSpiResolver` → `CapPowerStrategy` variants → import-linter contract, each mock-first with RED→GREEN gates, ending on a green `make lint && make test`.

---

## Appendix A — raw hardware survey (2026-09-25, device 192.168.1.160)

Facts captured on the target and from the vendor source; the design above cites these instead of assuming.

**Runtime / privilege**
- flint launched by `M5CardputerZero-APPLaunch` (`/usr/lib/systemd/user/APPLaunch.service`) as user `pi` (uid 1000). `/usr/bin/flint` execs `/opt/flint/.venv/bin/python -m flint`; `FLINT_TARGET=cardputer`. No setuid, no sudo wrapper.
- `sudo -n dtoverlay …` → "a password is required" (no passwordless sudo for `pi`). `/etc/sudoers.d` has no flint/dtoverlay/ext_5v rule.
- `/boot/firmware/config.txt` is `root:root 755` → not writable by `pi`.
- `pi` groups: `pi adm tty dialout cdrom sudo audio video plugdev games users netdev lpadmin gpio i2c spi render input`.

**GPIO**
- `gpiochip0` (54 lines), `gpiochip1/2/4` also present. On `gpiochip0`, line offset == BCM number.
- Current consumers seen: `line 4 "GPIO4" output consumer="grove_fun"`, `line 6 "GPIO6" input consumer="irq"`, `line 7 "GPIO7" output active-low consumer="spi0 CS1"`.
- `gpiod` (libgpiod) Python **2.2.0** (v2 API: `Chip`, `request_lines`, `LineSettings`, `LineRequest`, `EdgeEvent`).

**SPI**
- One master `spi0`. Devices: `spi0.0 → st7789v_lcd` (display, CE0); `spi0.1 → spidev` (present, CE1=GPIO7). `spi0.2` absent until the `spi0-spidev2-gpio22` overlay loads.
- `/usr/bin/{pinctrl,dtoverlay,gpioget,gpioset,gpioinfo}` present; `spidev` + `RPi.GPIO 0.7.2` importable in the venv.

**Power**
- `/sys/class/leds/ext_5v_out/brightness` = `root:gpio 664`, `max_brightness=1`, current `0`; `pi` (∈ gpio) **can write** → EXT5V enable without sudo. `grove_5v_out` also present.

**Vendor-code pin/mode facts**
- NFC (`Cap-CC1101-NFC`): `spidev0.2`, `spiConfig.mode=1`, kernel CS2=GPIO22, IRQ on `gpiochip0` (env `CAP_NFC_IRQ_GPIO`), power = GPIO26 POWER_EN + `ext_5v_out`.
- CC1101 (`Cap-CC1101-SubG-Chat/src/radio/linux_cc1101_backend.cpp`): `/dev/spidev0.1`, `mode=0, 500000 Hz, 8 bits`, kernel CS; `gpiochip0` GDO0=line 15, RF_SW0=line 14; power pinctrl G14/G15/G26 + GPIO26 + `ext_5v_out`.
- LoRa (`Cap-LoRa-1262/src/lora/cap_lora_1262.cpp`): `/dev/spidev0.1`; RadioLib `Module(cs=NC, irq=23, rst=26, busy=22)`; `PinNum::RST=26`; PI4IOE5V6408 on `/dev/i2c-1` addr `0x43`.
