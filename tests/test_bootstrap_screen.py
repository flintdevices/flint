from __future__ import annotations

from PIL import Image

from flint.core.dependency import Dependency
from flint.display.config import ScaledDraw
from pixie.screens.bootstrap_screen import BOOTSTRAP_DURATION, BootstrapScreen


def _dep(name: str, required: bool = True) -> Dependency:
    return Dependency(name=name, required=required)


def _screen(**kwargs) -> BootstrapScreen:
    return BootstrapScreen(
        missing_required=kwargs.get("missing_required", []),
        missing_optional=kwargs.get("missing_optional", []),
    )


def _render(screen: BootstrapScreen) -> None:
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    screen.render(draw, img)


# ------------------------------------------------------------------
# Initial state
# ------------------------------------------------------------------

def test_initial_state_not_done():
    s = _screen()
    assert not s.done
    assert not s.aborted


def test_splash_no_deps_advances_after_duration():
    s = _screen()
    s.tick(BOOTSTRAP_DURATION)
    assert s.done
    assert not s.aborted


def test_splash_timer_partial_tick_not_done():
    s = _screen()
    s.tick(BOOTSTRAP_DURATION - 0.1)
    assert not s.done


# ------------------------------------------------------------------
# State transitions
# ------------------------------------------------------------------

def test_splash_to_error_when_required_missing():
    s = _screen(missing_required=[_dep("nmap")])
    s.tick(BOOTSTRAP_DURATION)
    assert not s.done
    assert not s.aborted


def test_splash_to_warn_when_only_optional_missing():
    s = _screen(missing_optional=[_dep("aircrack-ng", required=False)])
    s.tick(BOOTSTRAP_DURATION)
    assert not s.done
    assert not s.aborted


def test_error_ok_continues_to_done_no_optional():
    s = _screen(missing_required=[_dep("nmap")])
    s.tick(BOOTSTRAP_DURATION)
    s.on_key("OK")
    assert s.done


def test_error_ok_transitions_to_warn_when_optional_present():
    s = _screen(missing_required=[_dep("nmap")], missing_optional=[_dep("hcxtools", False)])
    s.tick(BOOTSTRAP_DURATION)
    s.on_key("OK")
    assert not s.done


def test_warn_ok_sets_done():
    s = _screen(missing_optional=[_dep("aircrack-ng", False)])
    s.tick(BOOTSTRAP_DURATION)
    s.on_key("OK")
    assert s.done


def test_back_sets_aborted_in_error():
    s = _screen(missing_required=[_dep("nmap")])
    s.tick(BOOTSTRAP_DURATION)
    s.on_key("BACK")
    assert s.aborted
    assert not s.done


def test_back_sets_aborted_in_warn():
    s = _screen(missing_optional=[_dep("aircrack-ng", False)])
    s.tick(BOOTSTRAP_DURATION)
    s.on_key("BACK")
    assert s.aborted


def test_splash_ignores_keys():
    s = _screen(missing_required=[_dep("nmap")])
    s.on_key("OK")
    s.on_key("BACK")
    assert not s.done
    assert not s.aborted


# ------------------------------------------------------------------
# Scroll
# ------------------------------------------------------------------

def test_scroll_down_up():
    deps = [_dep(f"tool{i}") for i in range(20)]
    s = _screen(missing_required=deps)
    s.tick(BOOTSTRAP_DURATION)
    assert s._scroll == 0
    s.on_key("DOWN")
    assert s._scroll == 1
    s.on_key("UP")
    assert s._scroll == 0


def test_scroll_clamps_at_zero():
    s = _screen(missing_required=[_dep("nmap")])
    s.tick(BOOTSTRAP_DURATION)
    s.on_key("UP")
    assert s._scroll == 0


# ------------------------------------------------------------------
# Render smoke tests
# ------------------------------------------------------------------

def test_render_splash_no_crash():
    s = _screen()
    _render(s)


def test_render_error_no_crash():
    s = _screen(missing_required=[_dep("nmap"), _dep("masscan")])
    s.tick(BOOTSTRAP_DURATION)
    _render(s)


def test_render_warn_no_crash():
    s = _screen(missing_optional=[_dep("aircrack-ng", False)])
    s.tick(BOOTSTRAP_DURATION)
    _render(s)


def test_render_after_scroll_no_crash():
    deps = [_dep(f"tool{i}") for i in range(20)]
    s = _screen(missing_required=deps)
    s.tick(BOOTSTRAP_DURATION)
    for _ in range(5):
        s.on_key("DOWN")
    _render(s)


# ------------------------------------------------------------------
# Flint subclass — animated splash
# ------------------------------------------------------------------

def _flint_screen(**kwargs):
    from flint.ui.screens.bootstrap_screen import BootstrapScreen as FlintBootstrapScreen
    return FlintBootstrapScreen(
        missing_required=kwargs.get("missing_required", []),
        missing_optional=kwargs.get("missing_optional", []),
    )


def _flint_render(screen) -> None:
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    screen.render(draw, img)


def test_flint_splash_renders_without_crash():
    s = _flint_screen()
    _flint_render(s)


def test_flint_splash_renders_with_elapsed_time():
    """Animated frame should draw correctly at various elapsed values."""
    s = _flint_screen()
    for elapsed in [0.0, 0.5, 1.0, 1.5, 2.0]:
        s._elapsed = elapsed
        _flint_render(s)


def test_flint_splash_has_cyan_pixels():
    """Splash canvas must contain cyan pixels from the logo."""
    from pixie.screens.bootstrap_screen import _State
    s = _flint_screen()
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    s._state = _State.SPLASH
    s.render(draw, img)
    pixels = [img.getpixel((x, y)) for x in range(320) for y in range(170)]
    cyan = [p for p in pixels if p[2] > 150 and p[0] < 80]
    assert cyan, "flint splash must contain cyan pixels from the animated logo"


def test_flint_splash_blink_frame_no_crash():
    """Frame at blink close phase (frame=2 of 20fps) must not crash."""
    s = _flint_screen()
    s._elapsed = 2 / 20  # frame 2 = mid-close
    _flint_render(s)


# ------------------------------------------------------------------
# Splash frames
# ------------------------------------------------------------------

def test_splash_frames_cover_the_whole_splash_duration():
    from flint.ui.screens.bootstrap_screen import _FPS, _count_frames

    assert _count_frames() >= int(BOOTSTRAP_DURATION * _FPS)


def test_splash_draws_mascot_pixels_through_logical_image():
    from flint.ui.screens.bootstrap_screen import BootstrapScreen as FlintBootstrap
    from pixie.app_shell import LogicalImage

    s = FlintBootstrap(missing_required=[], missing_optional=[])
    s.tick(0.8)  # mid-flash
    physical = Image.new("RGB", (640, 340))
    img = LogicalImage(physical, 2)
    s.render(ScaledDraw(physical, scale=2), img)
    assert physical.getbbox() is not None
    # the mascot is centred: the screen corner stays background, the centre does not
    assert physical.getpixel((2, 2)) != physical.getpixel((320, 170))
