# ADR-0008: Backlight control via kernel sysfs interface

**Status:** Accepted  
**Date:** 2026-06-17  
**Category:** Architecture / Hardware

## Context

The CardputerZero display backlight is driven by the `m5stack,pwm-backlight` kernel driver (`pwm_bl_m5stack.c` from `m5stack-linux-dtoverlays`). The driver is wired to the m5ioe1 I²C GPIO expander (PWM channel 3 at 2 MHz) and registered under the standard Linux backlight subsystem.

The DTS node name is `backlight_pwm: backlight { ... }`, which causes the kernel to create:
```
/sys/class/backlight/backlight/brightness
```

The `brightness-levels` table has 101 entries (indices 0–100), mapping directly to PWM duty cycle. `default-brightness-level = <75>`.

The flint HAL previously had no backlight control. The old approach of writing directly to PY32 I²C registers was unnecessary once Linux is running — the kernel driver handles all hardware interaction.

## Decision

Implement `sys_backlight(level: int) -> None` as a direct write to the kernel backlight sysfs node:

```python
level = max(0, min(100, level))
open("/sys/class/backlight/backlight/brightness", "w").write(str(level))
```

- Level 0–100 maps to brightness-levels indices 0–100 (no scaling needed).
- Values outside the range are clamped silently.
- `OSError` is caught and silenced (unsupported targets: emulator, RPi 3B without overlay).
- Mock implementation is a no-op.

## Alternatives considered

1. **Direct I²C write to m5ioe1**: Requires knowing the register map and PWM channel encoding. Fragile — bypasses kernel driver, breaks if the driver reconfigures the peripheral. Rejected.
2. **Direct PWM via sysfs (`/sys/class/pwm/`)**: The PWM is on the m5ioe1 expander, not a BCM GPIO PWM channel. Not accessible via the standard Linux PWM sysfs. Rejected.
3. **`backlight` CLI tool**: An unnecessary subprocess for a trivial sysfs write. Rejected.

## Consequences

- `sys_backlight` added to `FlintHAL` abstract base, `RealSysHAL`, `MockSysHAL`, and `CompositeHAL`.
- Tools can dim the display (`ctx.hal.sys_backlight(30)`) or turn it off (`ctx.hal.sys_backlight(0)`) without hardware coupling.
- Sysfs path `/sys/class/backlight/backlight/brightness` is hardcoded — confirmed from DTS node name `backlight_pwm: backlight`. If M5Stack changes the DTS node name in a future OS release, the path must be updated.
- On targets without the overlay (emulator, RPi 3B), the call silently no-ops via `OSError` catch.
