import os
import sys
from unittest.mock import MagicMock, patch

os.environ["FLINT_MOCK_HAL"] = "1"


# ---------------------------------------------------------------------------
# build_display() routing
# ---------------------------------------------------------------------------

def test_build_display_uses_wayland_sdl_when_wayland_display_set(monkeypatch):
    """build_display() returns WaylandSDLDisplay when WAYLAND_DISPLAY is in env."""
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    with patch("flint.display.factory.FLINT_TARGET", "cardputer"), \
         patch("flint.display.factory.HEADLESS", False), \
         patch("flint.display.wayland_sdl_display.WaylandSDLDisplay.__init__", return_value=None):
        from flint.display.factory import build_display
        from flint.display.wayland_sdl_display import WaylandSDLDisplay
        result = build_display()
        assert isinstance(result, WaylandSDLDisplay)


def test_build_display_uses_framebuffer_without_wayland_display(monkeypatch):
    """build_display() falls back to FramebufferDisplay when WAYLAND_DISPLAY is absent."""
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    with patch("flint.display.factory.FLINT_TARGET", "cardputer"), \
         patch("flint.display.factory.HEADLESS", False), \
         patch("flint.display.framebuffer.FramebufferDisplay.__init__", return_value=None):
        from flint.display.factory import build_display
        from flint.display.framebuffer import FramebufferDisplay
        result = build_display()
        assert isinstance(result, FramebufferDisplay)


def test_build_display_honors_framebuffer_override_in_wayland_session(monkeypatch):
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    monkeypatch.setenv("FLINT_DISPLAY_BACKEND", "framebuffer")
    with patch("flint.display.factory.FLINT_TARGET", "cardputer"), \
         patch("flint.display.factory.HEADLESS", False), \
         patch("flint.display.framebuffer.FramebufferDisplay.__init__", return_value=None), \
         patch("flint.display.wayland_sdl_display.WaylandSDLDisplay.__init__", return_value=None) as wayland_init:
        from flint.display.factory import build_display
        from flint.display.framebuffer import FramebufferDisplay

        result = build_display()

    assert isinstance(result, FramebufferDisplay)
    wayland_init.assert_not_called()


def test_build_display_honors_wayland_override_without_wayland_variable(monkeypatch):
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.setenv("FLINT_DISPLAY_BACKEND", "wayland")
    with patch("flint.display.factory.FLINT_TARGET", "cardputer"), \
         patch("flint.display.factory.HEADLESS", False), \
         patch("flint.display.wayland_sdl_display.WaylandSDLDisplay.__init__", return_value=None):
        from flint.display.factory import build_display
        from flint.display.wayland_sdl_display import WaylandSDLDisplay

        result = build_display()

    assert isinstance(result, WaylandSDLDisplay)


# ---------------------------------------------------------------------------
# WaylandSDLDisplay behaviour
# ---------------------------------------------------------------------------

def _make_mock_pygame():
    """Return a mock pygame module that doesn't touch real hardware."""
    pg = MagicMock()
    pg.FULLSCREEN = 1
    pg.NOFRAME = 32
    pg.display.set_mode.return_value = MagicMock()
    return pg


def test_wayland_sdl_display_sets_sdl_videodriver_before_pygame_init():
    """WaylandSDLDisplay sets SDL_VIDEODRIVER=wayland before calling pygame.init()."""
    pg = _make_mock_pygame()
    seen_env: list[str] = []

    def _record_env(*_a, **_kw):
        seen_env.append(os.environ.get("SDL_VIDEODRIVER", ""))

    pg.init.side_effect = _record_env

    # Remove cached module so the patched sys.modules takes effect.
    # Remove SDL_VIDEODRIVER so setdefault() in __init__ actually writes it.
    sys.modules.pop("flint.display.wayland_sdl_display", None)
    with patch.dict("sys.modules", {"pygame": pg}), \
         patch.dict("os.environ", {}, clear=False) as env:
        env.pop("SDL_VIDEODRIVER", None)
        from flint.display.wayland_sdl_display import WaylandSDLDisplay
        WaylandSDLDisplay()

    assert seen_env == ["wayland"], f"SDL_VIDEODRIVER was {seen_env!r} when pygame.init() ran"


def test_wayland_sdl_display_show_blits_and_flips():
    """show() pushes the frame to pygame: frombuffer → blit → flip."""
    from PIL import Image

    pg = _make_mock_pygame()
    mock_screen = MagicMock()
    mock_surface = MagicMock()
    pg.display.set_mode.return_value = mock_screen
    pg.image.frombuffer.return_value = mock_surface

    sys.modules.pop("flint.display.wayland_sdl_display", None)
    with patch.dict("sys.modules", {"pygame": pg}):
        from flint.display.wayland_sdl_display import WaylandSDLDisplay
        display = WaylandSDLDisplay()

    img = Image.new("RGB", (320, 170), color=(0, 128, 255))
    display.show(img)

    pg.image.frombuffer.assert_called_once_with(img.tobytes(), (320, 170), "RGB")
    mock_screen.blit.assert_called_once_with(mock_surface, (0, 0))
    pg.display.flip.assert_called_once()


def test_wayland_sdl_display_show_is_noop_after_close():
    """show() does nothing after close() has been called."""
    from PIL import Image

    pg = _make_mock_pygame()
    pg.display.set_mode.return_value = MagicMock()

    sys.modules.pop("flint.display.wayland_sdl_display", None)
    with patch.dict("sys.modules", {"pygame": pg}):
        from flint.display.wayland_sdl_display import WaylandSDLDisplay
        display = WaylandSDLDisplay()

    display.close()
    pg.image.frombuffer.reset_mock()

    display.show(Image.new("RGB", (320, 170)))
    pg.image.frombuffer.assert_not_called()


def test_wayland_sdl_display_creates_fullscreen_window_at_device_resolution():
    """Window is created at 320×170 (device resolution, no emulator scaling)."""
    pg = _make_mock_pygame()
    pg.display.set_mode.return_value = MagicMock()

    sys.modules.pop("flint.display.wayland_sdl_display", None)
    with patch.dict("sys.modules", {"pygame": pg}):
        from flint.display.wayland_sdl_display import WaylandSDLDisplay
        WaylandSDLDisplay()

    call_args = pg.display.set_mode.call_args
    size = call_args[0][0]
    assert size == (320, 170), f"Expected (320, 170), got {size}"
