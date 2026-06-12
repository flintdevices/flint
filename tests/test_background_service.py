import os

os.environ["FLINT_MOCK_HAL"] = "1"

from flint.core.background_service import BackgroundServiceRuntime


class _ConcreteService(BackgroundServiceRuntime):
    _ICON = chr(0xF111)  # fa-circle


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
