# tests/test_web_runtime.py
import os
os.environ["FLINT_MOCK_HAL"] = "1"

from unittest.mock import MagicMock, patch
from flint.core.service_registry import ServiceRegistry
from flint.web.runtime import WebServerRuntime


def setup_function():
    ServiceRegistry._instances.clear()


def _ctx(autostart_val="0"):
    ctx = MagicMock()
    ctx.hal.storage_get.return_value = autostart_val
    ctx.screen_cast = MagicMock()
    ctx.remote_input = MagicMock()
    ctx.registry = MagicMock()
    return ctx


def test_should_autostart_false_by_default():
    r = WebServerRuntime()
    assert not r.should_autostart(_ctx("0"))


def test_should_autostart_true_when_storage_set():
    r = WebServerRuntime()
    assert r.should_autostart(_ctx("1"))


def test_should_autostart_true_when_env_set(monkeypatch):
    monkeypatch.setenv("FLINT_WEB", "1")
    # Reload config to pick up env var — simplest: pass ctx that returns "0" storage
    r = WebServerRuntime()
    # WEB_AUTO is read at import time, so we patch it directly
    with patch("flint.web.runtime.WEB_AUTO", True):
        assert r.should_autostart(_ctx("0"))


def test_autostart_calls_web_start():
    r = WebServerRuntime()
    ctx = _ctx("1")
    # patch the actual target inside the method
    with patch("flint.web.autostart.start") as mock_start:
        r.autostart(ctx)
    mock_start.assert_called_once_with(ctx.registry, ctx.screen_cast, ctx.remote_input, hal=ctx.hal)


def test_web_runtime_registered_in_service_registry():
    # Instantiate a new one to verify auto-registration works
    r = WebServerRuntime()
    assert r in ServiceRegistry._instances
