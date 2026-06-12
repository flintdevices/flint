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
