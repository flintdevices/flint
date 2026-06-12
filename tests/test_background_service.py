import os

os.environ["FLINT_MOCK_HAL"] = "1"

from flint.core.background_service import BackgroundServiceRuntime


class _ConcreteService(BackgroundServiceRuntime):
    _ICON = chr(0xF111)  # fa-circle

    def should_autostart(self, ctx) -> bool:
        return False

    def autostart(self, ctx) -> None:
        pass


def test_add_icon_appends():
    svc = _ConcreteService()
    icons: list = []
    svc.bind_status_icons(icons)
    svc._add_icon()
    assert chr(0xF111) in icons


def test_add_icon_is_idempotent():
    svc = _ConcreteService()
    icons: list = []
    svc.bind_status_icons(icons)
    svc._add_icon()
    svc._add_icon()
    assert icons.count(chr(0xF111)) == 1


def test_remove_icon_clears():
    svc = _ConcreteService()
    icons: list = []
    svc.bind_status_icons(icons)
    svc._add_icon()
    svc._remove_icon()
    assert chr(0xF111) not in icons


def test_remove_icon_tolerates_missing():
    svc = _ConcreteService()
    icons: list = []
    svc.bind_status_icons(icons)
    svc._remove_icon()  # should not raise


def test_no_icons_bound_add_does_nothing():
    svc = _ConcreteService()
    svc._add_icon()  # no list bound — should not raise


def test_no_icons_bound_remove_does_nothing():
    svc = _ConcreteService()
    svc._remove_icon()  # no list bound — should not raise


from flint.core.service_registry import ServiceRegistry, flint_background_service


def setup_function():
    ServiceRegistry._instances.clear()


def test_decorated_subclass_auto_registers():
    @flint_background_service
    class _AutoReg(BackgroundServiceRuntime):
        _ICON = chr(0xF010)
        def should_autostart(self, ctx): return False
        def autostart(self, ctx): pass

    instance = _AutoReg()
    assert instance in ServiceRegistry._instances


def test_plain_subclass_not_auto_registered():
    class _NoReg(BackgroundServiceRuntime):
        _ICON = chr(0xF011)
        def should_autostart(self, ctx): return False
        def autostart(self, ctx): pass

    instance = _NoReg()
    assert instance not in ServiceRegistry._instances
