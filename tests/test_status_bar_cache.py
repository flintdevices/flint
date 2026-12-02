"""Status bar: cached data (TTL) and cached rendering (round 31 follow-up).

Profile on the device (Pi Zero-class CM0, mock HAL): the status bar was ~18 ms
of a ~58 ms frame -- four-plus FreeType text draws and font re-opens every
frame for something that changes about once a minute -- and the real HAL read
`sys_battery_percent()` (0.9 ms) and `sys_battery_charging()` (3.2 ms) from
sysfs on EVERY frame. The bar is now re-drawn only when something it shows
changes (screen name, help marker, clock minute, battery, charging, icons),
and the cached pixels must be identical to a normal draw.
"""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest
from PIL import Image, ImageChops

from flint.display.config import ScaledDraw
from pixie.app_shell import AppShell
from pixie.capabilities import MockCapabilities
from pixie.nav_stack import NavStack
from pixie.status_provider import MockStatusProvider
from pixie.theme_provider import MockThemeProvider


# --------------------------------------------------------------------------- #
# Provider: battery / charging are read at most once per TTL
# --------------------------------------------------------------------------- #

class _CountingHal:
    def __init__(self, pct=80, charging=False):
        self.pct, self.charging = pct, charging
        self.pct_reads = 0
        self.charging_reads = 0

    def sys_battery_percent(self):
        self.pct_reads += 1
        if isinstance(self.pct, Exception):
            raise self.pct
        return self.pct

    def sys_battery_charging(self):
        self.charging_reads += 1
        return self.charging


class _Ctx:
    def __init__(self, hal):
        self.hal = hal
        self.status_icons = []


class _Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def _provider(hal, clock):
    from flint.ui.app_shell import _FlintStatusProvider
    return _FlintStatusProvider(_Ctx(hal), clock=clock)


def test_battery_and_charging_are_read_once_per_ttl_no_matter_how_often_asked():
    hal, clock = _CountingHal(), _Clock()
    p = _provider(hal, clock)
    for _ in range(100):                       # ~3 s of 30 FPS frames
        assert p.battery == 80
        assert p.charging is False
        clock.t += 0.03
    assert hal.pct_reads == 1
    assert hal.charging_reads == 1


def test_battery_and_charging_refresh_after_the_ttl():
    hal, clock = _CountingHal(pct=80), _Clock()
    p = _provider(hal, clock)
    assert p.battery == 80
    hal.pct, hal.charging = 79, True
    clock.t += 1.0
    assert p.battery == 80 and p.charging is False     # still cached
    clock.t += 60.0
    assert p.battery == 79 and p.charging is True      # refreshed
    assert hal.pct_reads == 2 and hal.charging_reads == 2


def test_a_failing_battery_read_still_degrades_to_none_and_is_not_retried_every_frame():
    hal, clock = _CountingHal(pct=OSError("no gauge")), _Clock()
    p = _provider(hal, clock)
    for _ in range(50):
        assert p.battery is None
        clock.t += 0.03
    assert hal.pct_reads == 1


# --------------------------------------------------------------------------- #
# AppShell: the cached bar must be pixel-identical to a normal draw
# --------------------------------------------------------------------------- #

class _Screen:
    """Content that changes EVERY frame and covers the whole canvas, including
    the rows right under the bar -- a stale cached strip bigger than the bar
    would show up as a mismatch."""

    def __init__(self, name="NFC", has_help=False):
        self.module_name = name
        self.has_help = has_help
        self.frame = 0

    def render(self, draw, img, theme):
        self.frame += 1
        shade = (self.frame * 7) % 200 + 30
        draw.rectangle([0, 0, img.width, img.height], fill=(shade, 255 - shade, 90))
        draw.rectangle([0, 17, img.width, 24], fill=((shade * 3) % 255, 40, shade))  # hugs the bar

    def on_key(self, key):
        return None


def _shell(scale, status, screen, cache):
    stack = NavStack()
    stack.push(screen)
    return AppShell(
        stack=stack, theme=MockThemeProvider(), status=status, caps=MockCapabilities(),
        draw_factory=lambda img: ScaledDraw(img, scale=scale), render_scale=scale,
        cache_status_bar=cache,
    )


def _same(a: Image.Image, b: Image.Image) -> bool:
    return a.size == b.size and ImageChops.difference(a, b).getbbox() is None


# every state the bar can show, in an order that mixes hits and misses
_STATES = [
    dict(time_str="10:41", battery=98, charging=False, icons=[], name="NFC", help=False),
    dict(time_str="10:41", battery=98, charging=False, icons=[], name="NFC", help=False),   # hit
    dict(time_str="10:41", battery=98, charging=False, icons=[], name="NFC", help=False),   # hit
    dict(time_str="10:42", battery=98, charging=False, icons=[], name="NFC", help=False),   # clock
    dict(time_str="10:42", battery=97, charging=False, icons=[], name="NFC", help=False),   # battery
    dict(time_str="10:42", battery=97, charging=True, icons=[], name="NFC", help=False),    # charging
    dict(time_str="10:42", battery=97, charging=True, icons=["wifi", "bt"], name="NFC", help=False),
    dict(time_str="10:42", battery=97, charging=True, icons=["wifi", "bt"], name="SUBGHZ", help=True),
    dict(time_str="10:42", battery=None, charging=False, icons=[], name="SUBGHZ", help=True),
    dict(time_str="10:42", battery=5, charging=False, icons=[], name="A VERY LONG TOOL NAME", help=False),
    dict(time_str="10:42", battery=5, charging=False, icons=[], name="A VERY LONG TOOL NAME", help=False),  # hit
]


@pytest.mark.parametrize("scale", [1, 2])
def test_cached_render_is_pixel_identical_to_an_uncached_render(scale):
    cached_status = MockStatusProvider()
    ref_status = MockStatusProvider()
    cached_screen, ref_screen = _Screen(), _Screen()
    cached = _shell(scale, cached_status, cached_screen, cache=True)
    ref = _shell(scale, ref_status, ref_screen, cache=False)

    for i, st in enumerate(_STATES):
        for status, screen in ((cached_status, cached_screen), (ref_status, ref_screen)):
            status._time_str, status._battery, status._charging = st["time_str"], st["battery"], st["charging"]
            status._status_icons = list(st["icons"])
            status._module_name = st["name"]
            screen.module_name, screen.has_help = st["name"], st["help"]
        assert _same(cached.render(), ref.render()), f"state #{i} {st} differs at scale {scale}"


def test_the_bar_is_not_redrawn_while_nothing_it_shows_changes():
    status, screen = MockStatusProvider(), _Screen()
    shell = _shell(1, status, screen, cache=True)
    for _ in range(40):
        shell.render()
    assert shell.status_bar_cache_misses == 1
    assert shell.status_bar_cache_hits == 39


def test_every_input_of_the_bar_invalidates_the_cache():
    status, screen = MockStatusProvider(), _Screen()
    shell = _shell(1, status, screen, cache=True)
    shell.render()
    misses = [shell.status_bar_cache_misses]
    for mutate in (
        lambda: setattr(status, "_time_str", "23:59"),
        lambda: setattr(status, "_battery", 12),
        lambda: setattr(status, "_charging", True),
        lambda: setattr(status, "_status_icons", ["wifi"]),
        lambda: setattr(screen, "module_name", "OTHER"),
        lambda: setattr(screen, "has_help", True),
    ):
        mutate()
        shell.render()
        misses.append(shell.status_bar_cache_misses)
        shell.render()      # second frame with the same inputs is a hit
        assert shell.status_bar_cache_misses == misses[-1]
    assert misses == list(range(1, 8))


def test_two_render_scales_do_not_evict_each_other():
    # the device (scale 1) and the web cast (scale 2) alternate frames
    status, screen = MockStatusProvider(), _Screen()
    shell = _shell(1, status, screen, cache=True)
    cast_factory = lambda img: ScaledDraw(img, scale=2)  # noqa: E731
    for _ in range(10):
        shell.render()
        shell.render(scale=2, draw_factory=cast_factory)
    assert shell.status_bar_cache_misses == 2      # one per scale, then all hits
