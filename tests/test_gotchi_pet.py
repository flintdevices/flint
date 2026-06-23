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


# ── Task 3: draw_egg ────────────────────────────────────────────────

def test_draw_egg_does_not_crash():
    from flint.gotchi.pet import draw_egg
    img, draw = _canvas()
    draw_egg(draw, 60, 60, frame=0, state="idle")


def test_draw_egg_changes_canvas():
    from flint.gotchi.pet import draw_egg
    img, draw = _canvas()
    before = img.tobytes()
    draw_egg(draw, 60, 60, frame=0, state="idle")
    assert img.tobytes() != before


def test_draw_egg_approval_draws_red():
    from flint.gotchi.pet import draw_egg
    img, draw = _canvas()
    draw_egg(draw, 60, 60, frame=0, state="approval")
    pixels = [img.getpixel((x, y)) for x in range(120) for y in range(120)]
    red = [p for p in pixels if p[0] > 180 and p[1] < 80 and p[2] < 80]
    assert red, "draw_egg approval must render red crack pixels"


# ── Task 4: draw_ghost_body and draw_ghost_tail ────────────────────

@pytest.mark.parametrize("tier", [1, 2, 3])
def test_draw_ghost_body_does_not_crash(tier):
    from flint.gotchi.pet import draw_ghost_body
    img, draw = _canvas()
    draw_ghost_body(draw, 60, 60, frame=0, state="idle", tier=tier)


@pytest.mark.parametrize("tier", [1, 2, 3])
def test_draw_ghost_tail_does_not_crash(tier):
    from flint.gotchi.pet import draw_ghost_tail
    img, draw = _canvas()
    draw_ghost_tail(draw, 60, 60, frame=0, state="idle", tier=tier)


def test_draw_ghost_tail_changes_canvas():
    from flint.gotchi.pet import draw_ghost_tail
    img, draw = _canvas()
    before = img.tobytes()
    draw_ghost_tail(draw, 60, 60, frame=0, state="idle", tier=1)
    assert img.tobytes() != before


@pytest.mark.parametrize("state", ["idle", "happy", "working"])
def test_draw_ghost_tail_animated_states(state):
    from flint.gotchi.pet import draw_ghost_tail
    img, draw = _canvas()
    for frame in range(64):
        draw_ghost_tail(draw, 60, 60, frame=frame, state=state, tier=2)


# ── Task 5: draw_eye_lens ──────────────────────────────────────────

@pytest.mark.parametrize("tier", [1, 2, 3])
def test_draw_eye_lens_does_not_crash(tier):
    from flint.gotchi.pet import draw_eye_lens
    img, draw = _canvas()
    draw_eye_lens(draw, 60, 60, frame=0, state="idle", tier=tier)


def test_draw_eye_lens_approval_red_pixels():
    from flint.gotchi.pet import draw_eye_lens
    img, draw = _canvas()
    draw_eye_lens(draw, 60, 60, frame=0, state="approval", tier=1)
    pixels = [img.getpixel((x, y)) for x in range(120) for y in range(120)]
    red = [p for p in pixels if p[0] > 180 and p[1] < 80 and p[2] < 80]
    assert red, "draw_eye_lens approval must draw red pixels"


@pytest.mark.parametrize("tier", [1, 2, 3])
@pytest.mark.parametrize("state", ["idle", "working", "thinking", "happy", "approval"])
def test_draw_eye_lens_all_states(tier, state):
    from flint.gotchi.pet import draw_eye_lens
    img, draw = _canvas()
    for frame in range(64):
        draw_eye_lens(draw, 60, 60, frame=frame, state=state, tier=tier)


# ── Task 6: draw_ghost_arms ────────────────────────────────────────

@pytest.mark.parametrize("tier", [2, 3])
def test_draw_ghost_arms_does_not_crash(tier):
    from flint.gotchi.pet import draw_ghost_arms
    img, draw = _canvas()
    draw_ghost_arms(draw, 60, 60, frame=0, state="idle", tier=tier)


def test_draw_ghost_arms_changes_canvas():
    from flint.gotchi.pet import draw_ghost_arms
    img, draw = _canvas()
    before = img.tobytes()
    draw_ghost_arms(draw, 60, 60, frame=0, state="idle", tier=2)
    assert img.tobytes() != before


# ── Task 7: draw_aura and draw_particles ───────────────────────────

def test_draw_aura_does_not_crash():
    from flint.gotchi.pet import draw_aura
    img, draw = _canvas()
    draw_aura(draw, 60, 60, frame=0, state="idle", tier=3)


def test_draw_particles_does_not_crash():
    from flint.gotchi.pet import draw_particles
    img, draw = _canvas()
    draw_particles(draw, 60, 60, frame=0, state="idle", tier=3)


def test_draw_particles_changes_canvas():
    from flint.gotchi.pet import draw_particles
    img, draw = _canvas()
    before = img.tobytes()
    draw_particles(draw, 60, 60, frame=0, state="happy", tier=3)
    assert img.tobytes() != before


def test_approval_uses_red_pixels():
    """approval state must draw red pixels — tier 1+ has eyes that go red."""
    from flint.gotchi.pet import render_pet
    img, draw = _canvas()
    render_pet(draw, 60, 60, tier=1, frame=0, state="approval")
    pixels = list(img.get_flattened_data())
    red = [p for p in pixels if p[0] > 180 and p[1] < 80 and p[2] < 80]
    assert red, "approval state must render red pixels for alert eyes"
