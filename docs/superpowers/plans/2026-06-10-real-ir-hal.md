# RealIrHAL Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement `RealIrHAL` for the M5Stack CardputerZero using the LIRC2 kernel interface, replacing `MockIrHAL` on real hardware for IR TX (GPIO12) and RX (GPIO13).

**Architecture:** A private `_lirc.py` helper encapsulates all LIRC2 device I/O (open, ioctl, write, read, select). `RealIrHAL` in `real/ir.py` wraps it with the `FlintHAL` interface. The HAL contract's `ir_receive` return type changes from `bytes` to `dict | None` to carry carrier frequency alongside timing data.

**Tech Stack:** Python stdlib only — `os`, `fcntl`, `select`, `struct`, `array`. No external dependencies. Kernel drivers: `pwm-ir-tx` (TX, `/dev/lirc0`), `gpio-ir` (RX, `/dev/lirc1`).

---

## File Map

| Action | Path | Responsibility |
|--------|------|---------------|
| Modify | `flint/hal/base.py` | Update `ir_receive` return type to `dict \| None` |
| Modify | `flint/hal/mock/ir.py` | Update `receive()` to return `dict \| None` |
| Modify | `flint/hal/boards/cardputer.py` | Set `ir_pins=IrPins(tx_gpio=12, rx_gpio=13)` |
| Create | `flint/hal/real/_lirc.py` | LIRC2 protocol: encode/decode timings, open/ioctl/write/read device |
| Create | `flint/hal/real/ir.py` | `RealIrHAL` — thin wrapper over `_lirc.py` |
| Modify | `flint/hal/assembly.py` | Wire `RealIrHAL` when `ir_pins` is not None |
| Create | `tests/test_ir_hal.py` | All LIRC2 + HAL contract tests |

---

## Task 1: Update HAL contract and mock

**Files:**
- Modify: `flint/hal/base.py` (lines ~144–149)
- Modify: `flint/hal/mock/ir.py`
- Test: `tests/test_ir_hal.py` (new)

- [ ] **Step 1.1: Write the failing test for mock contract**

Create `tests/test_ir_hal.py`:

```python
"""Tests for IR HAL contract and LIRC2 implementation."""
import pytest


def test_mock_ir_receive_returns_dict():
    from flint.hal.mock.ir import MockIrHAL
    hal = MockIrHAL()
    result = hal.receive(timeout=1.0)
    assert result is not None
    assert isinstance(result, dict)
    assert "freq" in result
    assert "data" in result
    assert isinstance(result["freq"], int)
    assert isinstance(result["data"], bytes)


def test_mock_ir_receive_freq_is_positive():
    from flint.hal.mock.ir import MockIrHAL
    hal = MockIrHAL()
    result = hal.receive(timeout=1.0)
    assert result["freq"] > 0


def test_mock_ir_send_accepts_bytes():
    from flint.hal.mock.ir import MockIrHAL
    hal = MockIrHAL()
    # Must not raise
    hal.send(b"\x00\x23\x00\xff", freq_hz=38000)
```

- [ ] **Step 1.2: Run tests to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_ir_hal.py -v
```

Expected: FAIL — `receive()` currently returns `bytes`, not `dict`.

- [ ] **Step 1.3: Update `flint/hal/base.py`**

Find the `ir_receive` abstract method (~line 148) and update its signature and docstring:

```python
@abstractmethod
def ir_receive(self, timeout: float) -> "dict | None":
    """Returns {"freq": int, "data": bytes} or None on timeout.

    data: timings as uint16 big-endian (mark, space, ...) in microseconds.
    freq: carrier frequency in Hz; defaults to 38000 if driver does not report.
    """
    ...
```

- [ ] **Step 1.4: Update `flint/hal/mock/ir.py`**

Replace the entire file:

```python
class MockIrHAL:
    def send(self, pattern: bytes, freq_hz: int = 38000) -> None:
        pass

    def receive(self, timeout: float) -> dict | None:
        return {"freq": 38000, "data": b"\x00\x23\x00\xff\x00\x23\x00\xff"}
```

- [ ] **Step 1.5: Run tests to verify they pass**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_ir_hal.py -v
```

Expected: 3 PASS.

- [ ] **Step 1.6: Run full test suite to check no regressions**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest -x -q
```

Expected: all pass. If any test fails due to `ir_receive` return type, fix it before proceeding.

- [ ] **Step 1.7: Commit**

```bash
git add flint/hal/base.py flint/hal/mock/ir.py tests/test_ir_hal.py
git commit -m "feat(hal/ir): update ir_receive contract to return dict|None"
```

---

## Task 2: Update board profile

**Files:**
- Modify: `flint/hal/boards/cardputer.py`

- [ ] **Step 2.1: Update `flint/hal/boards/cardputer.py`**

Replace `ir_pins=None,  # onboard IR GPIO not yet confirmed from schematics` with:

```python
ir_pins=IrPins(tx_gpio=12, rx_gpio=13),
```

The `IrPins` import is already at the top of the file via `from flint.hal.boards.profile import BoardProfile, GpsPins, RfPins, NfcPins, LoraPins`. Add `IrPins` to that import:

```python
from flint.hal.boards.profile import BoardProfile, GpsPins, IrPins, RfPins, NfcPins, LoraPins
```

- [ ] **Step 2.2: Run full test suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest -x -q
```

Expected: all pass.

- [ ] **Step 2.3: Commit**

```bash
git add flint/hal/boards/cardputer.py
git commit -m "feat(hal/boards): set ir_pins for CardputerZero (TX=GPIO12, RX=GPIO13)"
```

---

## Task 3: Implement `_lirc.py` — LIRC2 helpers

**Files:**
- Create: `flint/hal/real/_lirc.py`
- Test: `tests/test_ir_hal.py` (extend)

LIRC2 format reference:
- Each `uint32` word: top byte = type, bottom 3 bytes = duration in microseconds
- `0x00DDDDDD` = LIRC_MODE2_PULSE (mark — IR on)
- `0x02DDDDDD` = LIRC_MODE2_SPACE (space — IR off)
- `0x03DDDDDD` = LIRC_MODE2_TIMEOUT (end-of-burst sentinel from kernel)
- `pattern: bytes` in flint = alternating uint16 BE durations, starting with a mark

- [ ] **Step 3.1: Add LIRC2 send tests to `tests/test_ir_hal.py`**

Append to the file:

```python
def test_lirc_send_writes_correct_array(monkeypatch):
    """TX: verifies LIRC2 uint32 array shape and mark/space type bits."""
    import array
    from unittest.mock import patch, call

    written = []

    def fake_open(path, flags):
        return 42  # fake fd

    def fake_ioctl(fd, request, arg):
        pass

    def fake_write(fd, data):
        written.append(data)
        return len(data)

    def fake_close(fd):
        pass

    with patch("os.open", fake_open), \
         patch("fcntl.ioctl", fake_ioctl), \
         patch("os.write", fake_write), \
         patch("os.close", fake_close):
        from flint.hal.real._lirc import lirc_send
        # Two durations: mark=0x0023 (35µs), space=0x00ff (255µs)
        lirc_send("/dev/lirc0", b"\x00\x23\x00\xff", freq_hz=38000)

    assert len(written) == 1
    words = array.array("I")
    words.frombytes(written[0])
    assert len(words) == 2
    # Mark word: type bits = 0x00
    assert (words[0] & 0xFF000000) == 0x00000000
    assert (words[0] & 0x00FFFFFF) == 0x0023
    # Space word: type bits = 0x02000000
    assert (words[1] & 0xFF000000) == 0x02000000
    assert (words[1] & 0x00FFFFFF) == 0x00ff


def test_lirc_send_sets_carrier_frequency(monkeypatch):
    """TX: verifies ioctl is called with LIRC_SET_SEND_CARRIER and the given freq."""
    from unittest.mock import patch

    ioctl_calls = []

    with patch("os.open", return_value=42), \
         patch("fcntl.ioctl", lambda fd, req, arg: ioctl_calls.append((req, arg))), \
         patch("os.write", return_value=4), \
         patch("os.close"):
        from flint.hal.real._lirc import lirc_send, LIRC_SET_SEND_CARRIER
        lirc_send("/dev/lirc0", b"\x00\x23\x00\xff", freq_hz=56000)

    assert any(req == LIRC_SET_SEND_CARRIER and arg == 56000
               for req, arg in ioctl_calls)
```

- [ ] **Step 3.2: Run tests to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_ir_hal.py::test_lirc_send_writes_correct_array tests/test_ir_hal.py::test_lirc_send_sets_carrier_frequency -v
```

Expected: FAIL — `flint.hal.real._lirc` does not exist.

- [ ] **Step 3.3: Add LIRC2 receive tests to `tests/test_ir_hal.py`**

Append:

```python
def test_lirc_receive_burst(monkeypatch):
    """RX: verifies parsing of LIRC2 uint32 words into dict."""
    import array
    import struct
    from unittest.mock import patch

    # Two words: mark=100µs (0x00000064), space=200µs (0x020000C8), then timeout sentinel
    mark_word  = struct.pack("I", 0x00000064)
    space_word = struct.pack("I", 0x020000C8)
    timeout_word = struct.pack("I", 0x03000000)
    raw = mark_word + space_word + timeout_word

    def fake_open(path, flags):
        return 43

    def fake_select(rlist, wlist, xlist, timeout):
        return ([43], [], [])

    read_calls = [0]

    def fake_read(fd, n):
        if read_calls[0] == 0:
            read_calls[0] += 1
            return raw
        return b""

    def fake_ioctl(fd, req, arg=None):
        from flint.hal.real._lirc import LIRC_GET_REC_CARRIER
        if req == LIRC_GET_REC_CARRIER:
            return 38000
        return 0

    def fake_close(fd):
        pass

    with patch("os.open", fake_open), \
         patch("select.select", fake_select), \
         patch("os.read", fake_read), \
         patch("fcntl.ioctl", fake_ioctl), \
         patch("os.close", fake_close):
        from flint.hal.real._lirc import lirc_receive
        result = lirc_receive("/dev/lirc1", timeout=1.0)

    assert result is not None
    assert result["freq"] == 38000
    # data must contain mark=100 and space=200 as uint16 BE
    import struct as s
    durations = [s.unpack(">H", result["data"][i:i+2])[0]
                 for i in range(0, len(result["data"]), 2)]
    assert durations[0] == 100
    assert durations[1] == 200


def test_lirc_receive_timeout(monkeypatch):
    """RX: select returns empty → None."""
    from unittest.mock import patch

    with patch("os.open", return_value=43), \
         patch("select.select", return_value=([], [], [])), \
         patch("os.close"):
        from flint.hal.real._lirc import lirc_receive
        result = lirc_receive("/dev/lirc1", timeout=0.1)

    assert result is None


def test_lirc_receive_no_carrier(monkeypatch):
    """RX: ioctl raises OSError → freq defaults to 38000."""
    import struct
    from unittest.mock import patch

    mark_word    = struct.pack("I", 0x00000064)
    timeout_word = struct.pack("I", 0x03000000)
    raw = mark_word + timeout_word

    read_calls = [0]

    def fake_read(fd, n):
        if read_calls[0] == 0:
            read_calls[0] += 1
            return raw
        return b""

    def fake_ioctl(fd, req, arg=None):
        raise OSError("not supported")

    with patch("os.open", return_value=43), \
         patch("select.select", return_value=([43], [], [])), \
         patch("os.read", fake_read), \
         patch("fcntl.ioctl", fake_ioctl), \
         patch("os.close"):
        from flint.hal.real._lirc import lirc_receive
        result = lirc_receive("/dev/lirc1", timeout=1.0)

    assert result is not None
    assert result["freq"] == 38000


def test_lirc_receive_zero_carrier(monkeypatch):
    """RX: ioctl returns 0 → freq defaults to 38000."""
    import struct
    from unittest.mock import patch

    mark_word    = struct.pack("I", 0x00000064)
    timeout_word = struct.pack("I", 0x03000000)
    raw = mark_word + timeout_word

    read_calls = [0]

    def fake_read(fd, n):
        if read_calls[0] == 0:
            read_calls[0] += 1
            return raw
        return b""

    with patch("os.open", return_value=43), \
         patch("select.select", return_value=([43], [], [])), \
         patch("os.read", fake_read), \
         patch("fcntl.ioctl", return_value=0), \
         patch("os.close"):
        from flint.hal.real._lirc import lirc_receive
        result = lirc_receive("/dev/lirc1", timeout=1.0)

    assert result is not None
    assert result["freq"] == 38000
```

- [ ] **Step 3.4: Run all new tests to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_ir_hal.py -v -k "lirc"
```

Expected: all FAIL — module doesn't exist.

- [ ] **Step 3.5: Create `flint/hal/real/_lirc.py`**

```python
"""LIRC2 kernel interface helpers — IR TX and RX via /dev/lircN."""
from __future__ import annotations

import array
import fcntl
import os
import select
import struct

# ioctl request codes (linux/lirc.h)
LIRC_SET_SEND_CARRIER: int = 0x40046913
LIRC_GET_REC_CARRIER: int  = 0x80046919

# LIRC2 uint32 type masks
_LIRC_MODE2_PULSE:   int = 0x00000000
_LIRC_MODE2_SPACE:   int = 0x02000000
_LIRC_MODE2_TIMEOUT: int = 0x03000000
_LIRC_MODE2_MASK:    int = 0xFF000000
_LIRC_DURATION_MASK: int = 0x00FFFFFF

_DEFAULT_FREQ: int = 38000
_READ_CHUNK: int = 512  # bytes per os.read call


def lirc_send(dev: str, pattern: bytes, freq_hz: int = _DEFAULT_FREQ) -> None:
    """Transmit IR pulse pattern via LIRC2 device.

    pattern: alternating uint16 BE mark/space durations in microseconds,
             starting with a mark.
    """
    fd = os.open(dev, os.O_WRONLY)
    try:
        fcntl.ioctl(fd, LIRC_SET_SEND_CARRIER, freq_hz)
        words = array.array("I")
        n = len(pattern) // 2
        for i in range(n):
            duration = struct.unpack_from(">H", pattern, i * 2)[0]
            if i % 2 == 0:
                words.append(_LIRC_MODE2_PULSE | duration)
            else:
                words.append(_LIRC_MODE2_SPACE | duration)
        os.write(fd, words.tobytes())
    finally:
        os.close(fd)


def lirc_receive(dev: str, timeout: float) -> dict | None:
    """Receive one IR burst from LIRC2 device.

    Returns {"freq": int, "data": bytes} or None on timeout.
    data: alternating uint16 BE mark/space durations in microseconds.
    """
    fd = os.open(dev, os.O_RDONLY | os.O_NONBLOCK)
    try:
        ready, _, _ = select.select([fd], [], [], timeout)
        if not ready:
            return None

        durations: list[int] = []
        while True:
            chunk = os.read(fd, _READ_CHUNK)
            if not chunk:
                break
            for i in range(0, len(chunk), 4):
                word = struct.unpack_from("I", chunk, i)[0]
                word_type = word & _LIRC_MODE2_MASK
                if word_type == _LIRC_MODE2_TIMEOUT:
                    break
                durations.append(word & _LIRC_DURATION_MASK)
            else:
                continue
            break

        if not durations:
            return None

        try:
            freq = fcntl.ioctl(fd, LIRC_GET_REC_CARRIER, 0)
        except OSError:
            freq = 0
        if not freq:
            freq = _DEFAULT_FREQ

        data = b"".join(struct.pack(">H", min(d, 65535)) for d in durations)
        return {"freq": freq, "data": data}
    finally:
        os.close(fd)
```

- [ ] **Step 3.6: Run all LIRC tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_ir_hal.py -v -k "lirc"
```

Expected: all 6 PASS.

- [ ] **Step 3.7: Run full test suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest -x -q
```

Expected: all pass.

- [ ] **Step 3.8: Commit**

```bash
git add flint/hal/real/_lirc.py tests/test_ir_hal.py
git commit -m "feat(hal/ir): implement LIRC2 TX/RX helpers in _lirc.py"
```

---

## Task 4: Implement `RealIrHAL`

**Files:**
- Create: `flint/hal/real/ir.py`
- Test: `tests/test_ir_hal.py` (extend)

- [ ] **Step 4.1: Add RealIrHAL tests to `tests/test_ir_hal.py`**

Append:

```python
def test_real_ir_hal_send_delegates_to_lirc(monkeypatch):
    """RealIrHAL.send delegates to lirc_send with correct args."""
    from unittest.mock import patch

    calls = []

    with patch("flint.hal.real.ir.lirc_send", lambda dev, pattern, freq_hz: calls.append((dev, pattern, freq_hz))):
        from flint.hal.real.ir import RealIrHAL
        hal = RealIrHAL(tx_dev="/dev/lirc0", rx_dev="/dev/lirc1")
        hal.send(b"\x00\x23\x00\xff", freq_hz=56000)

    assert calls == [("/dev/lirc0", b"\x00\x23\x00\xff", 56000)]


def test_real_ir_hal_receive_delegates_to_lirc(monkeypatch):
    """RealIrHAL.receive delegates to lirc_receive and returns its result."""
    from unittest.mock import patch

    expected = {"freq": 38000, "data": b"\x00\x64"}

    with patch("flint.hal.real.ir.lirc_receive", return_value=expected):
        from flint.hal.real.ir import RealIrHAL
        hal = RealIrHAL(tx_dev="/dev/lirc0", rx_dev="/dev/lirc1")
        result = hal.receive(timeout=2.0)

    assert result == expected


def test_real_ir_hal_receive_timeout_returns_none(monkeypatch):
    """RealIrHAL.receive returns None when lirc_receive returns None."""
    from unittest.mock import patch

    with patch("flint.hal.real.ir.lirc_receive", return_value=None):
        from flint.hal.real.ir import RealIrHAL
        hal = RealIrHAL(tx_dev="/dev/lirc0", rx_dev="/dev/lirc1")
        result = hal.receive(timeout=0.1)

    assert result is None
```

- [ ] **Step 4.2: Run tests to verify they fail**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_ir_hal.py -v -k "real_ir"
```

Expected: FAIL — `flint.hal.real.ir` does not exist.

- [ ] **Step 4.3: Create `flint/hal/real/ir.py`**

```python
"""RealIrHAL — IR transmit/receive via LIRC2 kernel interface."""
from __future__ import annotations

from flint.hal.real._lirc import lirc_send, lirc_receive


class RealIrHAL:
    def __init__(self, tx_dev: str = "/dev/lirc0", rx_dev: str = "/dev/lirc1") -> None:
        self._tx_dev = tx_dev
        self._rx_dev = rx_dev

    def send(self, pattern: bytes, freq_hz: int = 38000) -> None:
        lirc_send(self._tx_dev, pattern, freq_hz)

    def receive(self, timeout: float) -> dict | None:
        return lirc_receive(self._rx_dev, timeout)
```

- [ ] **Step 4.4: Run all IR tests**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_ir_hal.py -v
```

Expected: all PASS.

- [ ] **Step 4.5: Run lint**

```bash
.venv/bin/ruff check flint/hal/real/_lirc.py flint/hal/real/ir.py
.venv/bin/mypy flint/hal/real/_lirc.py flint/hal/real/ir.py
```

Fix any issues before proceeding.

- [ ] **Step 4.6: Commit**

```bash
git add flint/hal/real/ir.py tests/test_ir_hal.py
git commit -m "feat(hal/ir): implement RealIrHAL wrapping LIRC2 helpers"
```

---

## Task 5: Wire `RealIrHAL` into assembly

**Files:**
- Modify: `flint/hal/assembly.py` (lines 65–72)

- [ ] **Step 5.1: Update the IR block in `flint/hal/assembly.py`**

Find the block:

```python
    # IR: select sub-HAL based on hw_config
    ir_slot = hw_cfg.ir
    if ir_slot.source == "onboard" and profile.ir_pins is not None:
        ir_hal = MockIrHAL()   # PENDING: real IR HAL — swap when implemented
    elif ir_slot.source == "external" and ir_slot.pins:
        ir_hal = MockIrHAL()   # PENDING: real IR HAL with external pins
    else:
        ir_hal = MockIrHAL()   # not configured
```

Replace it with:

```python
    # IR: select sub-HAL based on hw_config
    ir_slot = hw_cfg.ir
    if ir_slot.source == "onboard" and profile.ir_pins is not None:
        from flint.hal.real.ir import RealIrHAL
        ir_hal = RealIrHAL(tx_dev="/dev/lirc0", rx_dev="/dev/lirc1")
    elif ir_slot.source == "external" and ir_slot.pins:
        from flint.hal.real.ir import RealIrHAL
        ir_hal = RealIrHAL(tx_dev="/dev/lirc0", rx_dev="/dev/lirc1")
    else:
        ir_hal = MockIrHAL()
```

- [ ] **Step 5.2: Run full test suite**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest -x -q
```

Expected: all pass.

- [ ] **Step 5.3: Run lint**

```bash
.venv/bin/ruff check flint/hal/assembly.py
.venv/bin/mypy flint/hal/assembly.py
```

- [ ] **Step 5.4: Commit**

```bash
git add flint/hal/assembly.py
git commit -m "feat(hal/assembly): wire RealIrHAL for onboard and external IR slots"
```

---

## Task 6: Final check and lint

- [ ] **Step 6.1: Run full test suite and lint**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest -q
make lint
```

Expected: all tests pass, lint clean.

- [ ] **Step 6.2: Close issue #14**

```bash
gh issue close 14 --repo flintdevices/flint \
  --comment "GPIO confirmed from dtoverlay comments: TX=GPIO12 (pwm-ir-tx, alt4=PWM0), RX=GPIO13 (gpio-ir, pull-up). Implemented RealIrHAL via LIRC2 — see commits on this branch."
```

- [ ] **Step 6.3: Final commit if any leftover changes**

```bash
git status
# if clean, nothing to do
```
