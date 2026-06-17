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
