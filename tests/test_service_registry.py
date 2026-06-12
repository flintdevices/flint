# tests/test_service_registry.py
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest
from flint.core.service_registry import ServiceRegistry, flint_background_service
from flint.core.background_service import BackgroundServiceRuntime


def _make_service(name="Svc"):
    """Return a fresh decorated subclass + instance without polluting the registry."""
    @flint_background_service
    class _Svc(BackgroundServiceRuntime):
        _ICON = chr(0xF000)
        def should_autostart(self, ctx): return False
        def autostart(self, ctx): pass
    _Svc.__name__ = name
    return _Svc


def setup_function():
    ServiceRegistry._instances.clear()


def test_decorator_registers_instance_on_construction():
    Svc = _make_service()
    instance = Svc()
    assert instance in ServiceRegistry._instances


def test_register_twice_is_idempotent():
    Svc = _make_service()
    instance = Svc()
    ServiceRegistry.register(instance)  # second call
    assert ServiceRegistry._instances.count(instance) == 1


def test_bind_status_icons_reaches_all_services():
    Svc = _make_service()
    svc = Svc()
    icons: list = []
    ServiceRegistry.bind_status_icons(icons)
    svc._add_icon()
    assert chr(0xF000) in icons


def test_autostart_all_calls_autostart_when_should():
    calls = []

    @flint_background_service
    class _AutoSvc(BackgroundServiceRuntime):
        _ICON = chr(0xF001)
        def should_autostart(self, ctx): return True
        def autostart(self, ctx): calls.append("started")

    _AutoSvc()
    ServiceRegistry.autostart_all(ctx=object())
    assert calls == ["started"]


def test_autostart_all_skips_when_should_not():
    calls = []

    @flint_background_service
    class _SkipSvc(BackgroundServiceRuntime):
        _ICON = chr(0xF002)
        def should_autostart(self, ctx): return False
        def autostart(self, ctx): calls.append("started")

    _SkipSvc()
    ServiceRegistry.autostart_all(ctx=object())
    assert calls == []


def test_autostart_all_continues_after_exception():
    second_calls = []

    @flint_background_service
    class _FailSvc(BackgroundServiceRuntime):
        _ICON = chr(0xF003)
        def should_autostart(self, ctx): return True
        def autostart(self, ctx): raise RuntimeError("boom")

    @flint_background_service
    class _OkSvc(BackgroundServiceRuntime):
        _ICON = chr(0xF004)
        def should_autostart(self, ctx): return True
        def autostart(self, ctx): second_calls.append("ok")

    _FailSvc()
    _OkSvc()
    ServiceRegistry.autostart_all(ctx=object())  # must not raise
    assert second_calls == ["ok"]


def test_undecorated_class_not_registered():
    class _Plain(BackgroundServiceRuntime):
        _ICON = chr(0xF005)
        def should_autostart(self, ctx): return False
        def autostart(self, ctx): pass

    _Plain()
    for svc in ServiceRegistry._instances:
        assert not isinstance(svc, _Plain)
