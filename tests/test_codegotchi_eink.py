"""CodeGotchi must not animate on low-refresh displays."""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest
from unittest.mock import patch, MagicMock
from PIL import Image


def _make_ctx(refresh_interval_ms: int):
    from flint.hal.factory import get_hal
    from flint.hal.capabilities import DeviceCapabilities, PixelFormat
    from flint.core.context import FlintContext

    hal = get_hal()
    caps = DeviceCapabilities(
        has_keyboard=False,
        display_width=250,
        display_height=122,
        pixel_format=PixelFormat.MONO1BIT,
        display_refresh_interval_ms=refresh_interval_ms,
    )
    # Permanently override capabilities() on this hal instance
    hal.capabilities = lambda: caps
    return FlintContext(hal=hal)


def test_codegotchi_frame_counter_increments_on_tft():
    """On TFT (refresh_interval_ms=0), frame counter advances every render."""
    from tools.companion.codegotchi import CodeGotchiTool
    from flint.display.config import ScaledDraw

    ctx = _make_ctx(refresh_interval_ms=0)
    tool = CodeGotchiTool()

    with patch("tools.companion.codegotchi.CODEGOTCHI_RUNTIME"):
        tool.init(ctx)
        img = Image.new("RGB", (250, 122))
        draw = ScaledDraw(img, scale=1)
        frame_before = tool._frame
        with patch("tools.companion.codegotchi.render_pet"), \
             patch("tools.companion.codegotchi.draw_tool_header"), \
             patch("tools.companion.codegotchi.render_key_hints"):
            tool.render(draw, img)
        assert tool._frame != frame_before, "Frame counter must advance on TFT"


def test_codegotchi_frame_counter_frozen_on_eink():
    """On e-ink (refresh_interval_ms>0), frame counter must not advance."""
    from tools.companion.codegotchi import CodeGotchiTool
    from flint.display.config import ScaledDraw

    ctx = _make_ctx(refresh_interval_ms=2000)
    tool = CodeGotchiTool()

    with patch("tools.companion.codegotchi.CODEGOTCHI_RUNTIME"):
        tool.init(ctx)
        img = Image.new("RGB", (250, 122))
        draw = ScaledDraw(img, scale=1)
        with patch("tools.companion.codegotchi.render_pet"), \
             patch("tools.companion.codegotchi.draw_tool_header"), \
             patch("tools.companion.codegotchi.render_key_hints"):
            tool.render(draw, img)
            frame_after_first = tool._frame
            tool.render(draw, img)
        assert tool._frame == frame_after_first, "Frame counter must be frozen in e-ink mode"


def test_codegotchi_init_sets_eink_mode_from_caps():
    from tools.companion.codegotchi import CodeGotchiTool

    ctx_tft  = _make_ctx(refresh_interval_ms=0)
    ctx_eink = _make_ctx(refresh_interval_ms=2000)
    tool = CodeGotchiTool()

    with patch("tools.companion.codegotchi.CODEGOTCHI_RUNTIME"):
        tool.init(ctx_tft)
        assert tool._eink_mode is False

        tool.init(ctx_eink)
        assert tool._eink_mode is True


def test_codegotchi_deinit_resets_eink_mode():
    from tools.companion.codegotchi import CodeGotchiTool

    ctx_eink = _make_ctx(refresh_interval_ms=2000)
    tool = CodeGotchiTool()

    with patch("tools.companion.codegotchi.CODEGOTCHI_RUNTIME"):
        tool.init(ctx_eink)
        assert tool._eink_mode is True
        tool.deinit(ctx_eink)
        assert tool._eink_mode is False
