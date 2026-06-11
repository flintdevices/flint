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
