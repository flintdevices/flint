"""Verify render buffer dimensions come from HAL capabilities, not hardcoded globals."""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

from unittest.mock import patch, MagicMock
from PIL import Image


def test_run_bootstrap_accepts_caps_kwarg():
    """`_run_bootstrap` must accept a `caps` keyword argument."""
    import inspect
    from flint.main import _run_bootstrap
    sig = inspect.signature(_run_bootstrap)
    assert "caps" in sig.parameters, "_run_bootstrap must accept a 'caps' parameter"


def test_build_display_accepts_caps_kwarg():
    """`_build_display` must accept a `caps` keyword argument."""
    import inspect
    from flint.main import _build_display
    sig = inspect.signature(_build_display)
    assert "caps" in sig.parameters, "_build_display must accept a 'caps' parameter"


def test_framebuffer_uses_caps_dimensions_when_ioctl_unavailable():
    """FramebufferDisplay must use caps dims when kernel ioctl is unavailable."""
    import fcntl
    from flint.hal.capabilities import DeviceCapabilities, PixelFormat

    caps = DeviceCapabilities(
        has_keyboard=True,
        display_width=250,
        display_height=122,
        pixel_format=PixelFormat.RGB565,
        display_refresh_interval_ms=0,
    )

    def failing_ioctl(fd, request, buf=None):
        raise OSError("no device")

    with patch("os.path.exists", return_value=True), \
         patch("os.open", return_value=3), \
         patch("mmap.mmap") as mock_mmap, \
         patch("fcntl.ioctl", side_effect=failing_ioctl), \
         patch("flint.display.framebuffer.FramebufferDisplay._claim_console"):
        mock_mmap.return_value = MagicMock()
        from flint.display.framebuffer import FramebufferDisplay
        fb = FramebufferDisplay(caps)
        assert fb._width == 250
        assert fb._height == 122
        assert fb._fb_size == 250 * 122 * 2


def test_form_screen_scroll_uses_canvas_height():
    """After render with small canvas, on_key DOWN must use stored canvas height not 170."""
    from pixie.screens.form_screen_base import FormScreenBase, FormRow

    class TinyForm(FormScreenBase):
        def __init__(self):
            rows = [FormRow(key=f"r{i}", label=f"Row {i}", type="readonly", default="") for i in range(20)]
            super().__init__(title="Test", rows=rows, button_label=None)

    form_small  = TinyForm()
    form_normal = TinyForm()

    img_small  = MagicMock(spec=["width", "height"])
    img_small.width  = 250
    img_small.height = 50   # very small — only ~2 rows visible

    img_normal = MagicMock(spec=["width", "height"])
    img_normal.width  = 320
    img_normal.height = 170

    draw = MagicMock()
    with patch("pixie.screens.form_screen_base.draw_tool_header"), \
         patch("pixie.screens.form_screen_base.render_key_hints"), \
         patch("pixie.screens.form_screen_base.draw_scrollbar"), \
         patch("pixie.screens.form_screen_base.load_font", return_value=MagicMock()):
        form_small.render(draw, img_small)
        form_normal.render(draw, img_normal)

    # Navigate to bottom — small canvas has fewer visible rows, so more scrolling needed
    for _ in range(25):
        form_small.on_key("DOWN")
    small_offset = form_small._scroll_offset

    for _ in range(25):
        form_normal.on_key("DOWN")
    normal_offset = form_normal._scroll_offset

    assert small_offset > normal_offset, (
        f"Smaller canvas must scroll more (more rows hidden): small={small_offset} normal={normal_offset}"
    )


def test_bootstrap_screen_visible_rows_uses_canvas_height():
    """_visible_rows must use h, not 170."""
    from pixie.screens.bootstrap_screen import BootstrapScreen

    screen = BootstrapScreen(missing_required=[], missing_optional=[])
    rows_small  = screen._visible_rows(100)
    rows_normal = screen._visible_rows(170)

    assert rows_small < rows_normal, (
        f"Smaller canvas should have fewer visible rows: {rows_small} vs {rows_normal}"
    )


def test_bootstrap_on_key_down_uses_canvas_height():
    """on_key DOWN max_scroll must use stored canvas height, not hardcoded 170."""
    from pixie.screens.bootstrap_screen import BootstrapScreen

    deps = [MagicMock() for _ in range(20)]
    screen = BootstrapScreen(missing_required=deps, missing_optional=[])
    screen._state = screen._state.__class__["ERROR"]  # force to ERROR state

    img_small = MagicMock(spec=["width", "height", "size"])
    img_small.width  = 250
    img_small.height = 100
    img_small.size   = (250, 100)

    draw = MagicMock()
    with patch("pixie.screens.bootstrap_screen.load_font", return_value=MagicMock()), \
         patch("pixie.screens.bootstrap_screen.render_key_hints"):
        screen.render(draw, img_small)

    for _ in range(25):
        screen.on_key("DOWN")
    small_scroll = screen._scroll

    screen2 = BootstrapScreen(missing_required=deps, missing_optional=[])
    screen2._state = screen2._state.__class__["ERROR"]
    img_normal = MagicMock(spec=["width", "height", "size"])
    img_normal.width  = 320
    img_normal.height = 170
    img_normal.size   = (320, 170)
    with patch("pixie.screens.bootstrap_screen.load_font", return_value=MagicMock()), \
         patch("pixie.screens.bootstrap_screen.render_key_hints"):
        screen2.render(draw, img_normal)
    for _ in range(25):
        screen2.on_key("DOWN")
    normal_scroll = screen2._scroll

    assert small_scroll >= normal_scroll, (
        f"Smaller canvas should allow more scrolling: small={small_scroll} normal={normal_scroll}"
    )


def test_bootstrap_allocates_render_buffer_from_caps():
    """_run_bootstrap must create the PIL image using caps.display_width/height."""
    from flint.hal.factory import get_hal
    from flint.hal.capabilities import DeviceCapabilities, PixelFormat

    custom_caps = DeviceCapabilities(
        has_keyboard=False,
        display_width=250,
        display_height=122,
        pixel_format=PixelFormat.MONO1BIT,
        display_refresh_interval_ms=2000,
    )

    captured_images = []

    class RecordingDisplay:
        refresh_interval_ms = 0
        def show(self, img: Image.Image) -> None:
            captured_images.append((img.width, img.height))
        def close(self) -> None:
            pass

    class ImmediateDoneScreen:
        aborted = False
        _elapsed = 999

        def __init__(self):
            self.done = False

        def on_key(self, key): pass
        def render(self, draw, img): pass
        def tick(self, dt): self.done = True  # done after first frame

    display = RecordingDisplay()

    with patch("flint.ui.screens.bootstrap_screen.BootstrapScreen", return_value=ImmediateDoneScreen()), \
         patch("flint.main.collect_deps", return_value=([], [])), \
         patch("flint.main.EMULATOR_SCALE", 1):
        from flint.main import _run_bootstrap
        _run_bootstrap(display, [], MagicMock(), caps=custom_caps)

    assert len(captured_images) >= 1
    w, h = captured_images[0]
    assert w == 250, f"Expected width 250, got {w}"
    assert h == 122, f"Expected height 122, got {h}"
