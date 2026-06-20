"""Tests for the pixie depth/shadow system."""
from PIL import Image, ImageDraw
from pixie.primitives import _draw_shadow, draw_badge, draw_card


def _make_img(w=64, h=64):
    img = Image.new("RGB", (w, h), (26, 27, 40))  # BG_ELEVATED
    return img


def test_shadow_sm_right_edge_is_dark():
    """Level 1 shadow: right edge pixel is STONE_900."""
    img = _make_img()
    _draw_shadow(img, (4, 4, 30, 20), level=1)
    # right edge +1px at midpoint of bottom half
    r, g, b = img.getpixel((31, 12))
    assert (r, g, b) == (15, 16, 24)  # STONE_900


def test_shadow_sm_bottom_edge_is_dark():
    """Level 1 shadow: bottom edge pixel is STONE_900."""
    img = _make_img()
    _draw_shadow(img, (4, 4, 30, 20), level=1)
    r, g, b = img.getpixel((17, 21))
    assert (r, g, b) == (15, 16, 24)  # STONE_900


def test_shadow_sm_corner_pixel():
    """Level 1 shadow: corner pixel (x1+1, y1+1) is STONE_900."""
    img = _make_img()
    _draw_shadow(img, (4, 4, 30, 20), level=1)
    r, g, b = img.getpixel((31, 21))
    assert (r, g, b) == (15, 16, 24)  # STONE_900


def test_shadow_md_top_edge_is_illuminated():
    """Level 2 shadow: top edge is STONE_600 (illuminated face)."""
    img = _make_img()
    _draw_shadow(img, (4, 4, 30, 20), level=2)
    r, g, b = img.getpixel((17, 4))
    assert (r, g, b) == (37, 38, 56)  # STONE_600


def test_shadow_md_left_edge_is_illuminated():
    """Level 2 shadow: left edge is STONE_600."""
    img = _make_img()
    _draw_shadow(img, (4, 4, 30, 20), level=2)
    r, g, b = img.getpixel((4, 12))
    assert (r, g, b) == (37, 38, 56)  # STONE_600


def test_shadow_md_right_edge_is_shadow():
    """Level 2 shadow: right +1px is STONE_800."""
    img = _make_img()
    _draw_shadow(img, (4, 4, 30, 20), level=2)
    r, g, b = img.getpixel((31, 12))
    assert (r, g, b) == (22, 23, 34)  # STONE_800


def test_shadow_md_bottom_edge_is_shadow():
    """Level 2 shadow: bottom +1px is STONE_800."""
    img = _make_img()
    _draw_shadow(img, (4, 4, 30, 20), level=2)
    r, g, b = img.getpixel((17, 21))
    assert (r, g, b) == (22, 23, 34)  # STONE_800


def test_shadow_md_corner_pixel_is_deep():
    """Level 2 shadow: corner pixel (x1+1, y1+1) is STONE_900."""
    img = _make_img()
    _draw_shadow(img, (4, 4, 30, 20), level=2)
    r, g, b = img.getpixel((31, 21))
    assert (r, g, b) == (15, 16, 24)  # STONE_900


def test_shadow_invalid_level_raises():
    img = _make_img()
    import pytest
    with pytest.raises(ValueError):
        _draw_shadow(img, (4, 4, 30, 20), level=3)


def test_draw_card_has_illuminated_top_edge():
    """draw_card must render STONE_600 on the top edge (illuminated face)."""
    img = _make_img(64, 64)
    draw_card(img, (4, 4, 40, 30))
    r, g, b = img.getpixel((22, 4))
    assert (r, g, b) == (37, 38, 56)  # STONE_600


def test_draw_card_has_shadow_bottom_edge():
    """draw_card must render STONE_800 on bottom +1px (shadow)."""
    img = _make_img(64, 64)
    draw_card(img, (4, 4, 40, 30))
    r, g, b = img.getpixel((22, 31))
    assert (r, g, b) == (22, 23, 34)  # STONE_800


def test_draw_card_has_shadow_right_edge():
    """draw_card must render STONE_800 on right +1px (shadow)."""
    img = _make_img(64, 64)
    draw_card(img, (4, 4, 40, 30))
    r, g, b = img.getpixel((41, 17))
    assert (r, g, b) == (22, 23, 34)  # STONE_800


def test_draw_badge_has_shadow_sm():
    """draw_badge must render STONE_900 on right +1px (shadow_sm)."""
    img = _make_img(64, 64)
    draw_badge(img, (4, 4, 30, 14), "OK")
    r, g, b = img.getpixel((31, 9))
    assert (r, g, b) == (15, 16, 24)  # STONE_900
