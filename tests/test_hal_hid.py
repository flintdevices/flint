import os
os.environ["FLINT_MOCK_HAL"] = "1"

import inspect
import pytest
from flint.hal.factory import get_hal
from flint.hal.base import FlintHAL


@pytest.fixture
def hal():
    return get_hal()


def test_hid_inject_on_base_is_abstract():
    assert hasattr(FlintHAL, "hid_inject")
    assert getattr(
        inspect.getattr_static(FlintHAL, "hid_inject"), "__isabstractmethod__", False
    )


def test_mock_hid_inject_returns_none(hal):
    result = hal.hid_inject("STRING Hello World\n")
    assert result is None


def test_mock_hid_inject_with_layout(hal):
    result = hal.hid_inject("STRING Hello\n", layout="us")
    assert result is None


def test_mock_hid_inject_non_default_layout(hal):
    # Non-us layout must also be accepted without raising
    result = hal.hid_inject("STRING Olá\n", layout="br")
    assert result is None


def test_mock_hid_inject_empty_script(hal):
    # Empty script is a no-op, must not raise
    result = hal.hid_inject("")
    assert result is None


def test_mock_hid_inject_multiline_script(hal):
    script = "DELAY 500\nSTRING Hello\nENTER\n"
    result = hal.hid_inject(script)
    assert result is None


def test_mock_hid_inject_digits_and_punctuation(hal):
    assert hal.hid_inject("STRING line1, line2.\n") is None


def test_mock_hid_inject_function_keys_and_arrows(hal):
    assert hal.hid_inject("F5\nUP\nDOWN\nLEFT\nRIGHT\n") is None


def test_real_hid_inject_rejects_non_us_layout(monkeypatch, tmp_path):
    from flint.hal.real.hid import RealHidHAL

    fake_dev = tmp_path / "hidg0"
    monkeypatch.setattr("flint.hal.real.hid._HID_DEVICE", str(fake_dev))
    hal = RealHidHAL()
    with pytest.raises(NotImplementedError):
        hal.inject("STRING hi\n", layout="br")


def test_real_hid_inject_multi_modifier_line(monkeypatch, tmp_path):
    from flint.hal.real.hid import RealHidHAL

    fake_dev = tmp_path / "hidg0"
    monkeypatch.setattr("flint.hal.real.hid._HID_DEVICE", str(fake_dev))
    hal = RealHidHAL()
    hal.inject("CTRL ALT DELETE\n")
    written = fake_dev.read_bytes()
    # one press report (modifiers set, keycode set) + one release report (all zero)
    assert len(written) == 16
    press = written[:8]
    assert press[0] == (0x01 | 0x04)          # CTRL | ALT modifier bits
    assert press[2] != 0                       # DELETE keycode present
    assert written[8:] == bytes(8)             # release report


def test_real_hid_inject_digit_and_punctuation_keys(monkeypatch, tmp_path):
    from flint.hal.real.hid import RealHidHAL

    fake_dev = tmp_path / "hidg0"
    monkeypatch.setattr("flint.hal.real.hid._HID_DEVICE", str(fake_dev))
    hal = RealHidHAL()
    hal.inject("STRING 1,.\n")
    written = fake_dev.read_bytes()
    assert len(written) == 6 * 8               # 3 chars = 3 press+release pairs


def test_mock_hid_configure_gadget_records_call(hal):
    hal.hid_configure_gadget("acme", "acme kb", "dead", "beef")
    assert hal._hid.last_gadget_config == {
        "manufacturer": "acme", "product": "acme kb", "vid": "dead", "pid": "beef",
    }


def test_real_hid_configure_gadget_calls_helper_with_argv():
    from flint.hal.real.hid import RealHidHAL

    calls = []

    def fake_exec(argv):
        calls.append(argv)
        return (0, "")

    hal = RealHidHAL(exec_fn=fake_exec)
    hal.configure_gadget("acme", "acme kb", "dead", "beef")
    assert len(calls) == 1
    argv = calls[0]
    assert argv[0].endswith("flint-hid-gadget")
    assert argv[1:] == ["acme", "acme kb", "dead", "beef"]


def test_real_hid_configure_gadget_raises_on_helper_failure():
    from flint.core.errors import FlintHWUnavailableError
    from flint.hal.real.hid import RealHidHAL

    hal = RealHidHAL(exec_fn=lambda argv: (1, "gadget dir missing"))
    with pytest.raises(FlintHWUnavailableError):
        hal.configure_gadget("acme", "acme kb", "dead", "beef")


@pytest.mark.parametrize("manufacturer,product,vid,pid", [
    ("", "acme kb", "dead", "beef"),            # empty manufacturer
    ("acme", "acme kb", "ghij", "beef"),        # vid not hex
    ("acme", "acme kb", "dead", "bee"),         # pid wrong length
    ("a" * 33, "acme kb", "dead", "beef"),      # manufacturer too long
])
def test_real_hid_configure_gadget_rejects_invalid_input(manufacturer, product, vid, pid):
    from flint.hal.real.hid import RealHidHAL

    hal = RealHidHAL(exec_fn=lambda argv: (0, ""))
    with pytest.raises(ValueError):
        hal.configure_gadget(manufacturer, product, vid, pid)


def test_mock_hid_bind_unbind_gadget_tracks_state(hal):
    assert hal._hid.bound is False
    hal.hid_bind_gadget()
    assert hal._hid.bound is True
    hal.hid_unbind_gadget()
    assert hal._hid.bound is False


def test_real_hid_bind_gadget_calls_helper_with_bind_flag():
    from flint.hal.real.hid import RealHidHAL

    calls = []

    def fake_exec(argv):
        calls.append(argv)
        return (0, "")

    hal = RealHidHAL(exec_fn=fake_exec)
    hal.bind_gadget()
    assert len(calls) == 1
    assert calls[0][0].endswith("flint-hid-gadget")
    assert calls[0][1:] == ["--bind"]


def test_real_hid_unbind_gadget_calls_helper_with_unbind_flag():
    from flint.hal.real.hid import RealHidHAL

    calls = []

    def fake_exec(argv):
        calls.append(argv)
        return (0, "")

    hal = RealHidHAL(exec_fn=fake_exec)
    hal.unbind_gadget()
    assert len(calls) == 1
    assert calls[0][1:] == ["--unbind"]


def test_real_hid_bind_gadget_raises_on_helper_failure():
    from flint.core.errors import FlintHWUnavailableError
    from flint.hal.real.hid import RealHidHAL

    hal = RealHidHAL(exec_fn=lambda argv: (1, "gadget dir missing"))
    with pytest.raises(FlintHWUnavailableError):
        hal.bind_gadget()


def test_real_hid_unbind_gadget_raises_on_helper_failure():
    from flint.core.errors import FlintHWUnavailableError
    from flint.hal.real.hid import RealHidHAL

    hal = RealHidHAL(exec_fn=lambda argv: (1, "boom"))
    with pytest.raises(FlintHWUnavailableError):
        hal.unbind_gadget()


def test_real_hid_bind_gadget_without_exec_fn_raises():
    from flint.core.errors import FlintHWUnavailableError
    from flint.hal.real.hid import RealHidHAL

    hal = RealHidHAL()
    with pytest.raises(FlintHWUnavailableError):
        hal.bind_gadget()


def test_real_hid_unbind_gadget_without_exec_fn_raises():
    from flint.core.errors import FlintHWUnavailableError
    from flint.hal.real.hid import RealHidHAL

    hal = RealHidHAL()
    with pytest.raises(FlintHWUnavailableError):
        hal.unbind_gadget()


def test_real_hid_configure_gadget_without_exec_fn_raises():
    from flint.core.errors import FlintHWUnavailableError
    from flint.hal.real.hid import RealHidHAL

    hal = RealHidHAL()
    with pytest.raises(FlintHWUnavailableError):
        hal.configure_gadget("acme", "acme kb", "dead", "beef")


class _FlakyDevice:
    """Stand-in for the /dev/hidg0 file object: write() raises BlockingIOError
    (the dwc2-suspended-link symptom) for a caller-controlled number of calls,
    then succeeds."""

    def __init__(self, fail_writes: int) -> None:
        self._remaining_failures = fail_writes
        self.written = bytearray()
        self.closed = False

    def write(self, data: bytes) -> int:
        if self._remaining_failures > 0:
            self._remaining_failures -= 1
            raise BlockingIOError(11, "Resource temporarily unavailable")
        self.written += data
        return len(data)

    def flush(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True


def _write_gadget_identity(base, manufacturer="flint", product="flint BadKB",
                           vid="1d6b", pid="0104") -> None:
    (base / "strings" / "0x409").mkdir(parents=True, exist_ok=True)
    (base / "strings" / "0x409" / "manufacturer").write_text(manufacturer + "\n")
    (base / "strings" / "0x409" / "product").write_text(product + "\n")
    (base / "idVendor").write_text(f"0x{vid}\n")
    (base / "idProduct").write_text(f"0x{pid}\n")


def test_real_hid_inject_retries_transient_blocking_io_without_rebind(monkeypatch):
    from flint.hal.real.hid import RealHidHAL

    monkeypatch.setattr("flint.hal.real.hid._WRITE_RETRY_DELAY_S", 0)
    devices = [_FlakyDevice(fail_writes=1)]
    monkeypatch.setattr("flint.hal.real.hid.open", lambda *a, **k: devices[0], raising=False)
    exec_calls = []
    hal = RealHidHAL(exec_fn=lambda argv: exec_calls.append(argv) or (0, ""))

    hal.inject("a\n")

    assert exec_calls == []  # never needed to rebind for a single transient failure
    assert bytes(devices[0].written) == bytes([0, 0, 4, 0, 0, 0, 0, 0]) + bytes(8)


def test_real_hid_inject_recovers_via_rebind_after_persistent_blocking(monkeypatch, tmp_path):
    from flint.hal.real.hid import RealHidHAL

    _write_gadget_identity(tmp_path)
    monkeypatch.setattr("flint.hal.real.hid._GADGET_DIR", str(tmp_path))
    monkeypatch.setattr("flint.hal.real.hid._WRITE_RETRY_DELAY_S", 0)
    monkeypatch.setattr("flint.hal.real.hid._RESUME_DELAY_S", 0)

    devices = [_FlakyDevice(fail_writes=10), _FlakyDevice(fail_writes=0)]
    opened = []

    def fake_open(*a, **k):
        opened.append(1)
        return devices[len(opened) - 1]

    monkeypatch.setattr("flint.hal.real.hid.open", fake_open, raising=False)
    exec_calls = []
    hal = RealHidHAL(exec_fn=lambda argv: exec_calls.append(argv) or (0, ""))

    hal.inject("a\n")

    assert len(exec_calls) == 1
    assert exec_calls[0][1:] == ["flint", "flint BadKB", "1d6b", "0104"]
    assert devices[0].closed is True
    assert bytes(devices[1].written) == bytes([0, 0, 4, 0, 0, 0, 0, 0]) + bytes(8)


def test_real_hid_inject_propagates_blocking_io_if_rebind_does_not_help(monkeypatch, tmp_path):
    from flint.hal.real.hid import RealHidHAL

    _write_gadget_identity(tmp_path)
    monkeypatch.setattr("flint.hal.real.hid._GADGET_DIR", str(tmp_path))
    monkeypatch.setattr("flint.hal.real.hid._WRITE_RETRY_DELAY_S", 0)
    monkeypatch.setattr("flint.hal.real.hid._RESUME_DELAY_S", 0)

    monkeypatch.setattr(
        "flint.hal.real.hid.open",
        lambda *a, **k: _FlakyDevice(fail_writes=10_000), raising=False)
    hal = RealHidHAL(exec_fn=lambda argv: (0, ""))

    with pytest.raises(BlockingIOError):
        hal.inject("a\n")


def test_real_hid_inject_persistent_blocking_without_exec_fn_still_raises(monkeypatch, tmp_path):
    from flint.hal.real.hid import RealHidHAL

    _write_gadget_identity(tmp_path)
    monkeypatch.setattr("flint.hal.real.hid._GADGET_DIR", str(tmp_path))
    monkeypatch.setattr("flint.hal.real.hid._WRITE_RETRY_DELAY_S", 0)

    monkeypatch.setattr(
        "flint.hal.real.hid.open",
        lambda *a, **k: _FlakyDevice(fail_writes=10_000), raising=False)
    hal = RealHidHAL()  # no exec_fn: _recover_suspended_link must not raise

    with pytest.raises(BlockingIOError):
        hal.inject("a\n")
