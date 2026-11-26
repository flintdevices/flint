"""Tests for IR HAL contract and LIRC2 implementation."""
import array
import errno
import struct
from unittest.mock import patch

import pytest

from flint.hal.real import _lirc
from flint.hal.real._lirc import (
    LIRC_MODE2_FREQUENCY,
    LIRC_MODE2_PULSE,
    LIRC_MODE2_SPACE,
    LIRC_MODE2_TIMEOUT,
    LIRC_SET_SEND_CARRIER,
    LIRC_MAX_WRITE_US,
    LIRCBUF_SIZE,
    lirc_receive,
    lirc_send,
    pattern_to_durations,
    split_for_kernel,
)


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


def _be(*durations: int) -> bytes:
    return b"".join(struct.pack(">H", d) for d in durations)


def _capture_send(pattern: bytes, freq_hz: int = 38000):
    """Run lirc_send against a fake fd; return (written_words, ioctl_calls)."""
    written: list[bytes] = []
    ioctls: list[tuple[int, object]] = []
    with patch("os.open", return_value=42), \
         patch("fcntl.ioctl", lambda fd, req, arg: ioctls.append((req, arg))), \
         patch("os.write", lambda fd, data: written.append(data) or len(data)), \
         patch("os.close"):
        lirc_send("/dev/lirc0", pattern, freq_hz)
    assert len(written) == 1
    words = array.array("I")
    words.frombytes(written[0])
    return list(words), ioctls


# --- TX ----------------------------------------------------------------------

def test_lirc_send_writes_plain_durations():
    """TX raw mode takes plain alternating durations — no mode2 type bits."""
    words, _ = _capture_send(_be(35, 255, 40))
    assert words == [35, 255, 40]
    assert all(w & 0xFF000000 == 0 for w in words)


def test_lirc_send_drops_trailing_gap_to_get_odd_count():
    """Databases end frames with a gap (even count); the kernel wants odd (EINVAL)."""
    words, _ = _capture_send(_be(35, 255, 40, 34000))
    assert words == [35, 255, 40]
    assert len(words) % 2 == 1


def test_lirc_send_sets_carrier_as_u32_buffer():
    """LIRC_SET_SEND_CARRIER is _IOW(__u32): a bare int is read as an address → EFAULT."""
    _, ioctls = _capture_send(_be(35, 255, 40), freq_hz=56000)
    carrier = [arg for req, arg in ioctls if req == LIRC_SET_SEND_CARRIER]
    assert len(carrier) == 1
    assert isinstance(carrier[0], (bytes, bytearray))
    assert struct.unpack("=I", carrier[0])[0] == 56000


def test_lirc_send_rejects_empty_pattern():
    with pytest.raises(ValueError):
        pattern_to_durations(b"")


def test_unsplittable_oversize_pattern_is_rejected():
    """No inter-frame gap to cut at and over the kernel's 500 ms limit → clear error, not EINVAL."""
    with pytest.raises(ValueError, match="cannot be split"):
        split_for_kernel(pattern_to_durations(_be(*([1000] * 601))))


def test_split_for_kernel_cuts_only_at_interframe_gaps():
    frame = [9000, 4500] + [560, 560] * 8 + [560]          # 14.3 ms, odd, ends with a mark
    gap = 60000
    pattern = []
    for i in range(12):                                    # ~ 12 * 74 ms = 880 ms
        pattern += frame + ([gap] if i < 11 else [])
    segments = split_for_kernel(pattern)
    assert len(segments) == 2
    for seg, _ in segments:
        assert len(seg) % 2 == 1
        assert sum(seg) <= LIRC_MAX_WRITE_US
    assert segments[0][1] == gap and segments[1][1] == 0
    # nothing lost: segments + the cut gap reassemble the original
    rebuilt = segments[0][0] + [segments[0][1]] + segments[1][0]
    assert rebuilt == pattern


def test_split_for_kernel_property_lossless_and_within_limits():
    import random
    rng = random.Random(7)
    checked = 0
    for _ in range(500):
        pattern: list[int] = []
        frames = rng.randint(1, 40)
        for f in range(frames):
            pattern += [rng.randint(300, 9000) for _ in range(rng.choice([1, 3, 9, 33, 67]))]
            if f < frames - 1:
                pattern.append(rng.choice([200, 5000, 12000, 30000, 65535]))
        if len(pattern) % 2 == 0:
            pattern.pop()
        try:
            segments = split_for_kernel(pattern)
        except ValueError:
            continue                       # legitimately unsplittable: no usable gap
        rebuilt: list[int] = []
        for segment, gap in segments:
            assert len(segment) % 2 == 1
            assert len(segment) <= LIRCBUF_SIZE
            assert sum(segment) <= LIRC_MAX_WRITE_US
            rebuilt += segment + ([gap] if gap else [])
        assert rebuilt == pattern
        checked += 1
    assert checked > 100


def test_short_pattern_is_a_single_write():
    assert split_for_kernel([9000, 4500, 560]) == [([9000, 4500, 560], 0)]


def test_lirc_send_writes_long_code_in_segments_and_waits_out_the_gap():
    frame = [9000, 4500] + [560, 560] * 8 + [560]
    pattern = []
    for i in range(12):
        pattern += frame + ([60000] if i < 11 else [])
    written: list[int] = []
    sleeps: list[float] = []
    with patch("os.open", return_value=42), \
         patch("fcntl.ioctl"), \
         patch("os.write", lambda fd, data: written.append(len(data) // 4) or len(data)), \
         patch("os.close"), \
         patch("time.sleep", sleeps.append):
        lirc_send("/dev/lirc0", _be(*pattern))
    assert len(written) == 2
    assert sum(written) == len(pattern) - 1            # one cut gap consumed
    assert sleeps == [0.06]


def test_lirc_send_raises_on_short_write():
    with patch("os.open", return_value=42), \
         patch("fcntl.ioctl"), \
         patch("os.write", return_value=4), \
         patch("os.close") as close:
        with pytest.raises(OSError) as exc:
            lirc_send("/dev/lirc0", _be(35, 255, 40))
    assert exc.value.errno == errno.EIO
    close.assert_called_once()


def test_lirc_send_closes_fd_when_ioctl_fails():
    with patch("os.open", return_value=42), \
         patch("fcntl.ioctl", side_effect=OSError(errno.EFAULT, "Bad address")), \
         patch("os.close") as close:
        with pytest.raises(OSError):
            lirc_send("/dev/lirc0", _be(35, 255, 40))
    close.assert_called_once()


def test_every_shipped_code_is_transmittable():
    """Contract over the real databases: every code survives the kernel's rules."""
    from tools.ir import tvbgone

    codes = tvbgone._region_codes + tvbgone._brand_codes
    assert len(codes) > 1500
    for code in codes:
        durations = pattern_to_durations(code["data"])
        assert len(durations) % 2 == 1, code["name"]
        assert all(d > 0 for d in durations), code["name"]
        for segment, _gap in split_for_kernel(durations):
            assert len(segment) % 2 == 1, code["name"]
            assert len(segment) <= LIRCBUF_SIZE, code["name"]
            assert sum(segment) <= LIRC_MAX_WRITE_US, code["name"]


# --- RX ----------------------------------------------------------------------

def _rx(raw_chunks, ioctl_side_effect=None):
    """Run lirc_receive feeding ``raw_chunks`` (bytes or exceptions) to os.read."""
    chunks = list(raw_chunks)

    def fake_read(fd, n):
        if not chunks:
            return b""
        item = chunks.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    with patch("os.open", return_value=43), \
         patch("select.select", return_value=([43], [], [])), \
         patch("os.read", fake_read), \
         patch("os.close"):
        return lirc_receive("/dev/lirc1", timeout=1.0)


def _words(*ws: int) -> bytes:
    return struct.pack(f"={len(ws)}I", *ws)


def test_lirc_receive_burst():
    raw = _words(LIRC_MODE2_PULSE | 100, LIRC_MODE2_SPACE | 200, LIRC_MODE2_TIMEOUT)
    result = _rx([raw])
    assert result is not None
    durations = [struct.unpack(">H", result["data"][i:i + 2])[0]
                 for i in range(0, len(result["data"]), 2)]
    assert durations == [100, 200]
    assert result["freq"] == 38000


def test_lirc_receive_uses_frequency_word():
    raw = _words(LIRC_MODE2_FREQUENCY | 36000, LIRC_MODE2_PULSE | 100, LIRC_MODE2_TIMEOUT)
    assert _rx([raw])["freq"] == 36000


def test_lirc_receive_skips_leading_idle_space_and_ignores_non_durations():
    raw = _words(LIRC_MODE2_SPACE | 9000, LIRC_MODE2_PULSE | 100,
                 LIRC_MODE2_FREQUENCY | 38000, LIRC_MODE2_SPACE | 200, LIRC_MODE2_TIMEOUT)
    result = _rx([raw])
    durations = [struct.unpack(">H", result["data"][i:i + 2])[0]
                 for i in range(0, len(result["data"]), 2)]
    assert durations == [100, 200]


def test_lirc_receive_survives_eagain_before_timeout_word():
    """Non-blocking read drains before the TIMEOUT word arrives → must wait, not crash."""
    first = _words(LIRC_MODE2_PULSE | 100, LIRC_MODE2_SPACE | 200)
    second = _words(LIRC_MODE2_PULSE | 300, LIRC_MODE2_TIMEOUT)
    result = _rx([first, BlockingIOError(errno.EAGAIN, "again"), second])
    assert result is not None
    durations = [struct.unpack(">H", result["data"][i:i + 2])[0]
                 for i in range(0, len(result["data"]), 2)]
    assert durations == [100, 200, 300]


def test_lirc_receive_timeout_returns_none():
    with patch("os.open", return_value=43), \
         patch("select.select", return_value=([], [], [])), \
         patch("os.close"):
        assert lirc_receive("/dev/lirc1", timeout=0.1) is None


def test_lirc_receive_only_timeout_returns_none():
    assert _rx([_words(LIRC_MODE2_TIMEOUT)]) is None


# --- device discovery -----------------------------------------------------------

def test_find_lirc_device_picks_by_capability():
    feats = {"/dev/lirc0": _lirc.LIRC_CAN_SEND_PULSE, "/dev/lirc1": _lirc.LIRC_CAN_REC_MODE2}
    with patch("glob.glob", return_value=list(feats)), \
         patch.object(_lirc, "lirc_features", lambda p: feats[p]):
        assert _lirc.find_lirc_device(tx=True, fallback="/dev/x") == "/dev/lirc0"
        assert _lirc.find_lirc_device(tx=False, fallback="/dev/x") == "/dev/lirc1"


def test_find_lirc_device_follows_swapped_probe_order():
    feats = {"/dev/lirc0": _lirc.LIRC_CAN_REC_MODE2, "/dev/lirc1": _lirc.LIRC_CAN_SEND_PULSE}
    with patch("glob.glob", return_value=list(feats)), \
         patch.object(_lirc, "lirc_features", lambda p: feats[p]):
        assert _lirc.find_lirc_device(tx=True, fallback="/dev/x") == "/dev/lirc1"


def test_find_lirc_device_falls_back_when_nothing_matches():
    with patch("glob.glob", return_value=[]):
        assert _lirc.find_lirc_device(tx=True, fallback="/dev/lirc0") == "/dev/lirc0"


def test_real_ir_hal_autodetects_tx_lazily_and_caches():
    from flint.hal.real.ir import RealIrHAL

    lookups = []

    def fake_find(tx, fallback):
        lookups.append(tx)
        return "/dev/lirc7"

    sent = []
    with patch("flint.hal.real.ir.find_lirc_device", fake_find), \
         patch("flint.hal.real.ir.lirc_send", lambda d, p, f, duty=None: sent.append(d)):
        hal = RealIrHAL()
        assert lookups == []            # constructing must not touch /dev
        hal.send(b"\x00\x23\x00\xff\x00\x23")
        hal.send(b"\x00\x23\x00\xff\x00\x23")
    assert sent == ["/dev/lirc7", "/dev/lirc7"]
    assert lookups == [True]


def test_real_ir_hal_send_delegates_to_lirc(monkeypatch):
    """RealIrHAL.send delegates to lirc_send with correct args."""
    from unittest.mock import patch

    calls = []

    with patch("flint.hal.real.ir.lirc_send", lambda dev, pattern, freq_hz, duty=None: calls.append((dev, pattern, freq_hz))):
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


# --- duty cycle ---------------------------------------------------------------------

def _send_capturing_ioctls(duty, ioctl_side_effect=None):
    ioctls: list[tuple[int, object]] = []

    def fake_ioctl(fd, req, arg):
        ioctls.append((req, arg))
        if ioctl_side_effect and req == _lirc.LIRC_SET_SEND_DUTY_CYCLE:
            raise ioctl_side_effect

    with patch("os.open", return_value=42), patch("fcntl.ioctl", fake_ioctl), \
         patch("os.write", lambda fd, d: len(d)), patch("os.close"):
        lirc_send("/dev/lirc0", _be(35, 255, 40), 38000, duty)
    return ioctls


def test_duty_cycle_is_applied_as_percent_u32():
    ioctls = _send_capturing_ioctls(0.33)
    duty = [a for r, a in ioctls if r == _lirc.LIRC_SET_SEND_DUTY_CYCLE]
    assert len(duty) == 1 and struct.unpack("=I", duty[0])[0] == 33


def test_duty_cycle_none_leaves_driver_default():
    assert not [r for r, _ in _send_capturing_ioctls(None) if r == _lirc.LIRC_SET_SEND_DUTY_CYCLE]


def test_duty_cycle_unsupported_driver_is_not_fatal():
    _send_capturing_ioctls(0.5, OSError(errno.ENOTTY, "Inappropriate ioctl"))


def test_duty_cycle_other_errors_propagate():
    with pytest.raises(OSError):
        _send_capturing_ioctls(0.5, OSError(errno.EINVAL, "Invalid argument"))
