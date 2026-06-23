import pytest
from PIL import Image, ImageDraw


def _canvas():
    img = Image.new("RGB", (160, 160), (0, 0, 0))
    return img, ImageDraw.Draw(img)


def test_draw_flint_logo_does_not_crash():
    from flint.gotchi.logo import draw_flint_logo
    img, draw = _canvas()
    draw_flint_logo(draw, 80, 80, frame=0)


def test_draw_flint_logo_changes_canvas():
    from flint.gotchi.logo import draw_flint_logo
    img, draw = _canvas()
    before = img.tobytes()
    draw_flint_logo(draw, 80, 80, frame=0)
    assert img.tobytes() != before


def test_draw_flint_logo_has_cyan_pixels():
    """Logo must contain cyan pixels (crack + eye core)."""
    from flint.gotchi.logo import draw_flint_logo
    img, draw = _canvas()
    draw_flint_logo(draw, 80, 80, frame=0)
    pixels = [img.getpixel((x, y)) for x in range(160) for y in range(160)]
    cyan = [p for p in pixels if p[2] > 150 and p[0] < 80]
    assert cyan, "logo must render cyan pixels"


def test_draw_flint_logo_eye_open_at_frame_0():
    """Frame 0 is outside the blink window — eye should show cyan core."""
    from flint.gotchi.logo import _lid_t
    assert _lid_t(0) == 0.0


@pytest.mark.parametrize("frame", range(80))
def test_draw_flint_logo_full_blink_cycle_no_crash(frame):
    from flint.gotchi.logo import draw_flint_logo
    img, draw = _canvas()
    draw_flint_logo(draw, 80, 80, frame=frame)


def test_lid_t_closes_at_frame_1():
    """Frame 1 should be mid-close (0 < lid_t < 1)."""
    from flint.gotchi.logo import _lid_t
    assert 0 < _lid_t(1) < 1


def test_lid_t_fully_closed_at_frame_2():
    """Frame 2 is the last close frame — lid_t should be 1.0."""
    from flint.gotchi.logo import _lid_t
    assert _lid_t(2) == pytest.approx(1.0)


def test_lid_t_fully_open_after_open_phase():
    """Frame >= CLOSE + OPEN (=8) should have lid_t == 0."""
    from flint.gotchi.logo import _lid_t
    assert _lid_t(8) == 0.0
    assert _lid_t(59) == 0.0


def test_lid_t_next_blink_starts_at_period():
    """At frame == PERIOD (60), blink restarts: lid_t > 0."""
    from flint.gotchi.logo import _lid_t
    assert _lid_t(60) == 0.0   # first frame of next cycle, not yet closed
    assert _lid_t(61) > 0.0
