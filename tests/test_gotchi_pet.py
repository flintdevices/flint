import pytest

from PIL import Image, ImageDraw


def _canvas() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (120, 120), (0, 0, 0))
    return img, ImageDraw.Draw(img)


def test_render_tier_0_does_not_crash():
    from flint.gotchi.pet import render_pet
    img, draw = _canvas()
    render_pet(draw, 60, 60, tier=0, frame=0)


def test_render_tier_1_does_not_crash():
    from flint.gotchi.pet import render_pet
    img, draw = _canvas()
    render_pet(draw, 60, 60, tier=1, frame=8)


def test_render_tier_2_does_not_crash():
    from flint.gotchi.pet import render_pet
    img, draw = _canvas()
    render_pet(draw, 60, 60, tier=2, frame=0)


def test_render_tier_3_does_not_crash():
    from flint.gotchi.pet import render_pet
    img, draw = _canvas()
    render_pet(draw, 60, 60, tier=3, frame=15)


def test_render_changes_canvas():
    from flint.gotchi.pet import render_pet
    img, draw = _canvas()
    before = img.tobytes()
    render_pet(draw, 60, 60, tier=0, frame=0)
    assert img.tobytes() != before


def test_render_all_frames_do_not_crash():
    from flint.gotchi.pet import render_pet
    img, draw = _canvas()
    for frame in range(32):
        render_pet(draw, 60, 60, tier=0, frame=frame)


_ALL_STATES = ["idle", "working", "thinking", "approval", "happy"]
_ALL_TIERS = [0, 1, 2, 3]


@pytest.mark.parametrize("tier", _ALL_TIERS)
@pytest.mark.parametrize("state", _ALL_STATES)
def test_render_state_does_not_crash(tier, state):
    from flint.gotchi.pet import render_pet
    img, draw = _canvas()
    render_pet(draw, 60, 60, tier=tier, frame=0, state=state)


@pytest.mark.parametrize("tier", _ALL_TIERS)
@pytest.mark.parametrize("state", _ALL_STATES)
def test_render_state_changes_canvas(tier, state):
    from flint.gotchi.pet import render_pet
    img, draw = _canvas()
    before = img.tobytes()
    render_pet(draw, 60, 60, tier=tier, frame=0, state=state)
    assert img.tobytes() != before


def test_render_state_default_is_idle():
    """render_pet without state= must not raise — backward compat."""
    from flint.gotchi.pet import render_pet
    img, draw = _canvas()
    render_pet(draw, 60, 60, tier=0, frame=0)  # no state= kwarg


@pytest.mark.parametrize("frame", range(32))
def test_render_all_frames_idle(frame):
    from flint.gotchi.pet import render_pet
    img, draw = _canvas()
    render_pet(draw, 60, 60, tier=0, frame=frame, state="idle")


@pytest.mark.parametrize("frame", range(64))
def test_render_all_frames_thinking(frame):
    """thinking state uses 64-frame antenna cycle — must not crash on any frame."""
    from flint.gotchi.pet import render_pet
    img, draw = _canvas()
    render_pet(draw, 60, 60, tier=2, frame=frame, state="thinking")


def test_approval_uses_red_pixels():
    """approval state must draw red pixels — tier 1+ has eyes that go red."""
    from flint.gotchi.pet import render_pet
    img, draw = _canvas()
    render_pet(draw, 60, 60, tier=1, frame=0, state="approval")
    pixels = list(img.get_flattened_data())
    red = [p for p in pixels if p[0] > 180 and p[1] < 80 and p[2] < 80]
    assert red, "approval state must render red pixels for alert eyes"
