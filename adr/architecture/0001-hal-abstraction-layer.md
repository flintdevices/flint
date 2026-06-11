# ADR-0001

Title: Hardware Abstraction Layer (HAL) as the sole hardware interface
Status: Accepted
Category: Architecture
Tags: [hal, hardware, abstraction, testing, security]
Keywords: hal, hardware, mock, abstraction, subprocess, tool-contract
Summary: All hardware access in flint goes exclusively through FlintHAL. Tools never
call hardware APIs directly. Every HAL function has a real implementation and a
mock, enforced at PR time.
Related:
Date: 2026-06-11

---

## Context

Flint runs on three targets (emulator, CardputerZero, flipperone) and must be
testable without physical hardware. Tools need to drive Wi-Fi, Bluetooth, IR,
SubGHz, NFC, LoRa, nRF24, HID, storage, and system resources. Without a
disciplined boundary, hardware calls scatter across the codebase, making CI
impossible and creating shell-injection attack surface.

## Decision

All hardware access is mediated through `FlintHAL` (`flint/hal/base.py`), an
abstract base class that declares every hardware operation as an abstract method.
Tools reach the HAL only via `FlintContext` (injected at runtime by the shell).
Direct imports of platform libraries (`scapy`, `evdev`, `RPi.GPIO`, etc.) are
forbidden in tool code.

The HAL is composed from domain sub-HALs (wifi, bt, ir, rf, nfc, lora, nrf24,
hid, storage, sys) assembled by `CompositeHAL`. `factory.get_hal()` returns a
`CompositeHAL` built from either real or mock sub-HALs, selected by
`FLINT_MOCK_HAL` and `FLINT_TARGET`.

**Mock mandate:** every function added to `base.py` requires a corresponding
implementation in `flint/hal/mock/` that returns realistic fixture data (not
`None` or empty stubs). CI runs exclusively with mocks. PRs that add HAL
functions without a matching mock are rejected.

**No shell interpolation:** `sys_exec` and `sys_spawn` accept only `argv[]`
lists. `shell=True` and f-string command construction are prohibited project-wide.

## Consequences

- Tests run on any developer machine and in CI without hardware or privilege.
- Adding a hardware domain requires four coordinated changes: `base.py`,
  `real/<module>.py`, `mock/<module>.py`, `assembly.py`. This is intentional
  friction — incomplete additions are caught at PR review, not at runtime.
- Tool authors cannot bypass the HAL; the linter and code review enforce this.
- The mock layer must track the real layer. Divergence (realistic mock vs. stub)
  is the main maintenance risk and requires discipline in PR reviews.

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
