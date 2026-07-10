# ADR-0001

Title: Hardware access through three coordinated ports: FlintHAL, Display, Input
Status: Accepted (Amended)
Category: Architecture
Tags: [hal, display, input, hardware, abstraction, testing, security]
Keywords: hal, display, input, hardware, mock, abstraction, subprocess, tool-contract
Summary: Hardware access flows through three coordinated hardware ports —
FlintHAL (flint/hal/ for radios/system/storage), Display (flint/display/base.py
for the panel), and Input (flint/input/base.py for keys) — each with a real
adapter and a fallback/mock, all mock-first.
Related:
Date: 2026-06-11
Amended: 2026-07-10 — Recognised Display and Input as first-class hardware
ports alongside FlintHAL. Original ADR erroneously claimed HAL was the sole
hardware interface; in practice Display (panel) and Input (keyboard) have
always been parallel ports with their own ABCs, factories, real adapters, and
mocks.

---

## Context

Flint runs on three targets (emulator, CardputerZero, flipperone) and must be
testable without physical hardware. Tools need to drive Wi-Fi, Bluetooth, IR,
SubGHz, NFC, LoRa, nRF24, HID, storage, and system resources. Without a
disciplined boundary, hardware calls scatter across the codebase, making CI
impossible and creating shell-injection attack surface.

## Decision (Amended)

Hardware access flows through three coordinated hardware ports, each with its
own ABC, factory, real adapter, and mock:

| Port | ABC | Responsibility |
|------|-----|----------------|
| `FlintHAL` | `flint/hal/base.py` | Radios (Wi-Fi, BT, IR, RF, NFC, LoRa, nRF24), HID, storage, system/sysfs |
| `Display` | `flint/display/base.py` | Panel — push a PIL Image to the physical display |
| `Input` | `flint/input/base.py` | Keyboard/button — non-blocking key read |

Tools reach all three ports via `FlintContext` (injected at runtime by the
shell). Direct imports of platform libraries (`scapy`, `evdev`, `RPi.GPIO`,
etc.) are forbidden in tool code — tools must never touch a driver directly.

`FlintHAL` is composed from domain sub-HALs (wifi, bt, ir, rf, nfc, lora,
nrf24, hid, storage, sys) assembled by `CompositeHAL`. `factory.get_hal()`
returns a `CompositeHAL` built from either real or mock sub-HALs, selected by
`FLINT_MOCK_HAL` and `FLINT_TARGET`.

**Mock-first mandate applies to all three ports:** every function added to a
`base.py` requires a corresponding mock implementation that returns realistic
fixture data (not `None` or empty stubs). CI runs exclusively with mocks. PRs
that add hardware-port functions without a matching mock are rejected.

**No shell interpolation:** `sys_exec` and `sys_spawn` accept only `argv[]`
lists. `shell=True` and f-string command construction are prohibited project-wide.

## Consequences

- Tests run on any developer machine and in CI without hardware or privilege.
- Adding a hardware domain requires four coordinated changes: `base.py`,
  `real/<module>.py`, `mock/<module>.py`, `assembly.py`. This is intentional
  friction — incomplete additions are caught at PR review, not at runtime.
- Tool authors cannot bypass the three hardware ports; the linter and code
  review enforce this.
- The mock layer must track the real layer. Divergence (realistic mock vs. stub)
  is the main maintenance risk and requires discipline in PR reviews.
- The original ADR overstated the HAL's role — `Display` and `Input` are
  independent hardware ports, not sub-HALs. They follow the same
  abstraction/factory/mock pattern but are not part of `CompositeHAL`.

## Alternatives Considered

1. **Direct platform calls in tools with a test-time monkeypatch** — rejected
   because monkeypatching is per-test, fragile, and easy to forget. A mandatory
   abstract base class is a compile-time guarantee.

2. **Thin OS-shim only (no domain sub-HALs)** — rejected because a single
   monolithic HAL class with 50+ methods becomes unmaintainable. Domain
   sub-HALs (`WifiHAL`, `IRHAL`, etc.) isolate concerns and let sub-teams own
   their domain without merge conflicts.

3. **Dependency injection via constructor parameters in each tool** — rejected
   because it requires every tool to declare its hardware dependencies explicitly
   and makes the tool contract variable across tools. A single `ctx.hal` object
   is simpler and uniform.
