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
