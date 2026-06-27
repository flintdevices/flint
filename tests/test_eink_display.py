"""Tests for EinkDisplay — all mocked, no hardware needed."""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import pytest
from unittest.mock import patch, MagicMock
from PIL import Image


@pytest.fixture
def mock_spi():
    with patch.dict("sys.modules", {
        "spidev": MagicMock(),
        "RPi": MagicMock(),
        "RPi.GPIO": MagicMock(),
    }):
        yield


def _make_caps(w=250, h=122):
    from flint.hal.capabilities import DeviceCapabilities, PixelFormat
    return DeviceCapabilities(
        has_keyboard=False,
        display_width=w,
        display_height=h,
        pixel_format=PixelFormat.MONO1BIT,
        display_refresh_interval_ms=2000,
    )


def test_rgb_to_1bit_white_image(mock_spi):
    from flint.display.eink_display import rgb_to_1bit
    img = Image.new("RGB", (250, 122), (255, 255, 255))
    buf = rgb_to_1bit(img)
    # SSD1680 RAM: 250 Y-positions × 16 bytes (128-bit X axis, 122 active)
    assert len(buf) == 250 * 16
    assert all(b == 0xFF for b in buf)   # white = 1 in e-ink convention


def test_rgb_to_1bit_black_image(mock_spi):
    from flint.display.eink_display import rgb_to_1bit
    img = Image.new("RGB", (250, 122), (0, 0, 0))
    buf = rgb_to_1bit(img)
    assert len(buf) == 250 * 16
    # Bytes 0-14 of each 16-byte column cover rows 0-119 — must be all 0x00.
    # Byte 15 covers rows 120-127; rows 122-127 are padding (remain 0xFF bits).
    # The active rows 120-121 clear bits 7 and 6, leaving byte 15 = 0x3F max.
    for col in range(250):
        base = col * 16
        assert all(b == 0x00 for b in buf[base:base + 15]), f"col {col}: active bytes must be 0x00"
        assert buf[base + 15] & 0xC0 == 0x00, f"col {col}: rows 120-121 must be black in byte 15"


def test_rgb_to_1bit_buffer_layout(mock_spi):
    """Single black pixel at (col=0, row=0) — all others white.

    The packer flips left-right, so logical column 0 lands on the last gate
    (250-1=249), i.e. byte 249*16.
    """
    from flint.display.eink_display import rgb_to_1bit
    img = Image.new("RGB", (250, 122), (255, 255, 255))
    img.putpixel((0, 0), (0, 0, 0))
    buf = rgb_to_1bit(img)
    idx = 249 * 16
    assert buf[idx] & 0x80 == 0x00, "pixel (col=0,row=0) must clear bit 7 of buf[249*16]"
    assert all(b == 0xFF for i, b in enumerate(buf) if i != idx), \
        "no other bytes should be affected"


def test_eink_display_throttles_excess_frames(mock_spi):
    """show() called faster than refresh_interval_ms must drop excess frames."""
    from flint.display.eink_display import EinkDisplay
    caps = _make_caps()

    with patch("flint.display.eink_display.EinkDisplay._hw_init"), \
         patch("flint.display.eink_display.EinkDisplay._full_refresh") as mock_refresh:
        display = EinkDisplay(caps)
        init_calls = mock_refresh.call_count  # 1 for the startup clear
        display._last_refresh_at = time.monotonic()  # pretend just refreshed

        img = Image.new("RGB", (250, 122), (255, 255, 255))
        display.show(img)
        display.show(img)

        assert mock_refresh.call_count == init_calls, "Frames must be dropped within throttle window"


def test_eink_display_allows_frame_after_interval(mock_spi):
    """show() must call _full_refresh after refresh_interval_ms has elapsed."""
    from flint.display.eink_display import EinkDisplay
    caps = _make_caps()

    with patch("flint.display.eink_display.EinkDisplay._hw_init"), \
         patch("flint.display.eink_display.EinkDisplay._full_refresh") as mock_refresh:
        display = EinkDisplay(caps)
        init_calls = mock_refresh.call_count  # 1 for the startup clear
        display._last_refresh_at = time.monotonic() - 3.0  # 3s ago > 2000ms interval

        img = Image.new("RGB", (250, 122), (255, 255, 255))
        display.show(img)

        assert mock_refresh.call_count == init_calls + 1


def test_eink_display_skips_unchanged_frames(mock_spi):
    """Identical content must not re-trigger a full refresh — avoids periodic flash."""
    from flint.display.eink_display import EinkDisplay
    caps = _make_caps()

    with patch("flint.display.eink_display.EinkDisplay._hw_init"), \
         patch("flint.display.eink_display.EinkDisplay._full_refresh") as mock_refresh:
        display = EinkDisplay(caps)
        init_calls = mock_refresh.call_count  # 1 for the startup clear
        img = Image.new("RGB", (250, 122), (255, 255, 255))

        display._last_refresh_at = time.monotonic() - 3.0
        display.show(img)                                    # first frame → refresh
        display._last_refresh_at = time.monotonic() - 3.0   # interval elapsed again
        display.show(img)                                    # identical → must skip

        assert mock_refresh.call_count == init_calls + 1, "Unchanged frame must not refresh"

        changed = Image.new("RGB", (250, 122), (0, 0, 0))
        display._last_refresh_at = time.monotonic() - 3.0
        display.show(changed)                               # different → refresh
        assert mock_refresh.call_count == init_calls + 2, "Changed frame must refresh"


def test_eink_refresh_interval_ms_property(mock_spi):
    from flint.display.eink_display import EinkDisplay
    caps = _make_caps()
    with patch("flint.display.eink_display.EinkDisplay._hw_init"):
        display = EinkDisplay(caps)
        assert display.refresh_interval_ms == 2000
