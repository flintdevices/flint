# RealIrHAL Design — TX/RX via LIRC2

**Date:** 2026-06-10  
**Status:** Approved  
**Closes:** flintdevices/flint#14

---

## Context

GPIO pins for the onboard IR emitter and receiver were confirmed from the official
CardputerZero dtoverlay comments:

- TX: GPIO12 — `pwm-ir-tx` overlay, alt4 = PWM0
- RX: GPIO13 — `gpio-ir` overlay, pull-up

This unblocks implementation of `RealIrHAL`, which was previously stuck on pending
schematic confirmation (issue #14).

---

## HAL Contract Changes

### `flint/hal/base.py`

`ir_receive` return type changes from `bytes` to `dict | None`:

```python
@abstractmethod
def ir_receive(self, timeout: float) -> dict | None:
    """Returns {"freq": int, "data": bytes} or None on timeout.

    data: timings encoded as uint16 big-endian (mark, space, mark, space, ...)
    in microseconds, alternating mark/space starting with mark.
    freq: carrier frequency in Hz (e.g. 38000). Falls back to 38000 if the
    kernel driver does not report a carrier frequency.
    """
```

`ir_send` signature is unchanged:

```python
@abstractmethod
def ir_send(self, pattern: bytes, freq_hz: int = 38000) -> None: ...
```

`None` return on timeout is consistent with `rf_receive`, `lora_receive`, `gps_read`.

---

## New File: `flint/hal/real/_lirc.py`

Encapsulates the LIRC2 kernel protocol. No HAL interface knowledge — just device I/O.

### TX: `lirc_send(dev: str, pattern: bytes, freq_hz: int) -> None`

1. Open `dev` (e.g. `/dev/lirc0`) with `os.open(dev, os.O_WRONLY)`
2. Set carrier: `fcntl.ioctl(fd, LIRC_SET_SEND_CARRIER, freq_hz)`
3. Convert `pattern` (uint16 BE pairs) to LIRC2 `uint32` array.
   The pattern encodes alternating mark/space durations starting with a mark.
   Each uint16 duration maps to one uint32 word:
   - Mark words (positions 0, 2, 4, …): `duration` (type bits = 0x00 → LIRC_MODE2_PULSE)
   - Space words (positions 1, 3, 5, …): `duration | 0x02000000` (type bits = 0x02 → LIRC_MODE2_SPACE)
4. `os.write(fd, array.tobytes())` — blocks until kernel finishes transmitting
5. `os.close(fd)` in a `finally` block

### RX: `lirc_receive(dev: str, timeout: float) -> dict | None`

1. Open `dev` (e.g. `/dev/lirc1`) with `os.O_RDONLY | os.O_NONBLOCK`
2. `select.select([fd], [], [], timeout)` — return `None` if no data within timeout
3. Read `uint32` words in a loop until `LIRC_MODE2_TIMEOUT` (0x03000000) or empty read
4. Strip MSB to get duration; accumulate as mark/space list
5. Read carrier: `fcntl.ioctl(fd, LIRC_GET_REC_CARRIER)` — default to 38000 if 0 or OSError
6. Pack durations as uint16 BE, return `{"freq": int, "data": bytes}`

LIRC2 constants (defined locally, no external dependency):
```python
LIRC_SET_SEND_CARRIER = 0x40046913
LIRC_GET_REC_CARRIER  = 0x80046919
LIRC_MODE2_PULSE      = 0x00000000
LIRC_MODE2_SPACE      = 0x02000000
LIRC_MODE2_TIMEOUT    = 0x03000000
LIRC_MODE2_MASK       = 0xFF000000
```

---

## Updated: `flint/hal/real/ir.py`

```python
class RealIrHAL:
    def __init__(self, tx_dev: str = "/dev/lirc0", rx_dev: str = "/dev/lirc1"):
        self._tx_dev = tx_dev
        self._rx_dev = rx_dev

    def send(self, pattern: bytes, freq_hz: int = 38000) -> None:
        lirc_send(self._tx_dev, pattern, freq_hz)

    def receive(self, timeout: float) -> dict | None:
        return lirc_receive(self._rx_dev, timeout)
```

Stateless per-call. Thread-safe (no shared mutable state).

---

## Updated: `flint/hal/mock/ir.py`

```python
class MockIrHAL:
    def send(self, pattern: bytes, freq_hz: int = 38000) -> None:
        pass

    def receive(self, timeout: float) -> dict | None:
        # Minimal plausible NEC burst
        return {"freq": 38000, "data": b"\x00\x23\x00\xff\x00\x23\x00\xff"}
```

---

## Updated: `flint/hal/boards/cardputer.py`

```python
ir_pins=IrPins(tx_gpio=12, rx_gpio=13)
```

Removes `ir_pins=None` and the pending comment.

---

## Updated: `flint/hal/assembly.py`

```python
if ir_slot.source == "onboard" and profile.ir_pins is not None:
    from flint.hal.real.ir import RealIrHAL
    ir_hal = RealIrHAL(tx_dev="/dev/lirc0", rx_dev="/dev/lirc1")
elif ir_slot.source == "external" and ir_slot.pins:
    from flint.hal.real.ir import RealIrHAL
    ir_hal = RealIrHAL(tx_dev="/dev/lirc0", rx_dev="/dev/lirc1")
else:
    ir_hal = MockIrHAL()
```

Device node paths are hardcoded for now. If hardware exposes different names,
`HwConfigStore` can override them later.

---

## Tests

File: `tests/test_ir_hal.py`

| Test | What it checks |
|------|---------------|
| `test_lirc_send_writes_correct_array` | Mocks `os.open`/`os.write`/`ioctl`; verifies LIRC2 array has alternating mark (MSB=0) / space (MSB=0x02000000) words and correct byte count |
| `test_lirc_send_sets_carrier_frequency` | Verifies `ioctl(LIRC_SET_SEND_CARRIER, freq_hz)` is called with the given freq |
| `test_lirc_receive_burst` | Mocks `select` returning data + LIRC_MODE2_TIMEOUT word; verifies dict with `freq` and `data` keys |
| `test_lirc_receive_timeout` | Mocks `select` returning `[]`; verifies `None` return |
| `test_lirc_receive_no_carrier` | `ioctl(LIRC_GET_REC_CARRIER)` raises OSError; verifies freq defaults to 38000 |
| `test_lirc_receive_zero_carrier` | `ioctl` returns 0; verifies freq defaults to 38000 |
| `test_mock_ir_receive_returns_dict` | Verifies mock returns `{"freq": int, "data": bytes}` |

---

## Issue #14 Closure

Close with comment:
> GPIO confirmed from dtoverlay comments: TX=GPIO12 (pwm-ir-tx, alt4=PWM0), RX=GPIO13 (gpio-ir, pull-up). Implemented in `RealIrHAL` via LIRC2 — see commit [hash].
