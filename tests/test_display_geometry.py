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
