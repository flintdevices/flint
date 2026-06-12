import os

os.environ["FLINT_MOCK_HAL"] = "1"

import pytest

from flint.ble.findmy_runtime import FINDMY_RUNTIME, FindMyRuntime


@pytest.fixture
def runtime():
    # Fresh instance per test; don't use the module-level singleton
    r = FindMyRuntime()
    yield r
    # Clean up active state
    r._active = False
    r._status_icons = None


def test_initially_not_active(runtime):
    assert not runtime.active


def test_mark_active_sets_flag(runtime):
    runtime.mark_active()
    assert runtime.active


def test_mark_stopped_clears_flag(runtime):
    runtime.mark_active()
    runtime.mark_stopped()
    assert not runtime.active


def test_mark_active_adds_icon(runtime):
    icons: list = []
    runtime.bind_status_icons(icons)
    runtime.mark_active()
    assert chr(0xF3C5) in icons


def test_mark_stopped_removes_icon(runtime):
    icons: list = []
    runtime.bind_status_icons(icons)
    runtime.mark_active()
    runtime.mark_stopped()
    assert chr(0xF3C5) not in icons


def test_mark_stopped_without_active_is_safe(runtime):
    runtime.mark_stopped()  # should not raise


def test_singleton_is_findmy_runtime():
    assert isinstance(FINDMY_RUNTIME, FindMyRuntime)


from unittest.mock import MagicMock, patch
from flint.core.service_registry import ServiceRegistry


def setup_function():
    ServiceRegistry._instances.clear()


def _ctx(beacon_val="0"):
    ctx = MagicMock()
    ctx.hal.storage_get.return_value = beacon_val
    return ctx


def test_should_autostart_false_by_default():
    r = FindMyRuntime()
    assert not r.should_autostart(_ctx("0"))


def test_should_autostart_true_when_storage_set():
    r = FindMyRuntime()
    assert r.should_autostart(_ctx("1"))


def test_should_autostart_returns_false_on_exception():
    r = FindMyRuntime()
    ctx = MagicMock()
    ctx.hal.storage_get.side_effect = OSError("no storage")
    assert not r.should_autostart(ctx)


def test_autostart_calls_findmy_start():
    r = FindMyRuntime()
    ctx = _ctx("1")
    with patch("flint.ble.findmy_autostart.start") as mock_start:
        r.autostart(ctx)
    mock_start.assert_called_once_with(ctx.hal)


def test_findmy_runtime_registered_in_service_registry():
    # Instantiate a new one to verify auto-registration works
    r = FindMyRuntime()
    assert r in ServiceRegistry._instances
