import os
os.environ["FLINT_MOCK_HAL"] = "1"

from PIL import Image
from pixie.render_target import MockRenderTarget
from pixie.status_bar import StatusBar
from pixie.theme_provider import MockThemeProvider


def _render(battery=69, **kwargs):
    img = Image.new("RGB", (320, 170))
    draw = MockRenderTarget(320, 170)
    bar = StatusBar()
    theme = MockThemeProvider()
    bar.render(
        draw, img, theme,
        time_str="13:37",
        battery=battery,
        module_name="TEST",
        **kwargs,
    )


def test_render_without_new_params_does_not_raise():
    _render()


def test_render_with_connectivity_glyphs_does_not_raise():
    _render(connectivity=["", ""])  # FA wifi + signal glyphs


def test_render_with_battery_style_icon_does_not_raise():
    _render(battery_style="icon")


def test_render_with_battery_style_text_does_not_raise():
    _render(battery_style="text")


def test_render_with_none_battery_and_connectivity_does_not_raise():
    _render(battery=None, connectivity=[""])


def test_render_with_charging_does_not_raise():
    _render(charging=True)


class _FakeCtx:
    def __init__(self, hal):
        self.hal = hal


class _FakeHal:
    def __init__(self, value, charging=False):
        self._value = value
        self._charging = charging

    def sys_battery_percent(self):
        if isinstance(self._value, Exception):
            raise self._value
        return self._value

    def sys_battery_charging(self):
        if isinstance(self._charging, Exception):
            raise self._charging
        return self._charging


def _provider_battery(value):
    from flint.ui.app_shell import _FlintStatusProvider
    return _FlintStatusProvider(_FakeCtx(_FakeHal(value))).battery


def _provider_charging(value):
    from flint.ui.app_shell import _FlintStatusProvider
    return _FlintStatusProvider(_FakeCtx(_FakeHal(69, charging=value))).charging


def test_status_provider_reads_hal_battery_percent():
    assert _provider_battery(69) == 69


def test_status_provider_maps_unavailable_battery_to_none():
    assert _provider_battery(-1) is None


def test_status_provider_swallows_hal_errors():
    assert _provider_battery(RuntimeError("boom")) is None


def test_status_provider_with_mock_hal_returns_percent():
    from flint.core.context import FlintContext
    from flint.hal.factory import get_hal
    from flint.ui.app_shell import _FlintStatusProvider

    pct = _FlintStatusProvider(FlintContext(hal=get_hal())).battery
    assert pct is None or 0 <= pct <= 100


def test_status_provider_reads_hal_battery_charging():
    assert _provider_charging(True) is True
    assert _provider_charging(False) is False


def test_status_provider_swallows_charging_hal_errors():
    assert _provider_charging(RuntimeError("boom")) is False


def test_status_provider_with_mock_hal_returns_charging_bool():
    from flint.core.context import FlintContext
    from flint.hal.factory import get_hal
    from flint.ui.app_shell import _FlintStatusProvider

    assert isinstance(_FlintStatusProvider(FlintContext(hal=get_hal())).charging, bool)


# --- ADR-0022: help marker ---------------------------------------------------

class _Spy:
    def __init__(self):
        from pixie.render_target import MockRenderTarget
        self._inner = MockRenderTarget(320, 170)
        self.texts: list[str] = []

    def text(self, xy, text, **kw):
        self.texts.append(text)
        self._inner.text(xy, text, **kw)

    def __getattr__(self, name):
        return getattr(self._inner, name)


def _render_spy(**kwargs):
    spy = _Spy()
    StatusBar().render(
        spy, Image.new("RGB", (320, 170)), MockThemeProvider(),
        time_str="13:37", battery=69, module_name="TEST", **kwargs,
    )
    return spy.texts


def test_help_marker_drawn_when_help_available():
    from pixie.status_bar import HELP_MARKER
    assert HELP_MARKER in _render_spy(help_hint=True)


def test_help_marker_absent_by_default():
    from pixie.status_bar import HELP_MARKER
    assert HELP_MARKER not in _render_spy()


# --- battery charging indicator ---------------------------------------------

def test_charging_draws_bolt_glyph():
    from pixie.status_bar import _FA_BOLT
    assert _FA_BOLT in _render_spy(charging=True)


def test_not_charging_omits_bolt_glyph():
    from pixie.status_bar import _FA_BOLT
    assert _FA_BOLT not in _render_spy(charging=False)


def test_help_marker_is_translated():
    from pixie import i18n as pixie_i18n

    pixie_i18n.set_translator(lambda s: {"h:help": "h:ajuda"}.get(s, s))
    try:
        assert "h:ajuda" in _render_spy(help_hint=True)
    finally:
        pixie_i18n.set_translator(None)
