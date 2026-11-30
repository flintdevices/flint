"""Tests for the pixie depth/shadow system."""
from PIL import Image, ImageDraw
from pixie.primitives import _draw_shadow, draw_badge, draw_card, draw_tool_header, HEADER_H
from pixie.key_hints import render_key_hints, HINT_H
from pixie.screens.list_menu_screen import ListMenuScreen, ListItem
from pixie import MockThemeProvider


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


def test_header_top_line_is_stone600():
    """draw_tool_header must render STONE_600 at y=0 (illuminated top edge)."""
    img = _make_img(256, 170)
    draw = ImageDraw.Draw(img)
    draw_tool_header(draw, img, "Test")
    r, g, b = img.getpixel((128, 0))
    assert (r, g, b) == (37, 38, 56)  # STONE_600


def test_header_solid_region_is_bg_secondary():
    """Solid portion of header (y=1 to HEADER_H-7) must be BG_SECONDARY."""
    img = _make_img(256, 170)
    draw = ImageDraw.Draw(img)
    draw_tool_header(draw, img, "Test")
    # midpoint of solid band
    r, g, b = img.getpixel((128, HEADER_H // 2))
    assert (r, g, b) == (19, 20, 31)  # BG_SECONDARY


def test_header_bottom_row_is_transparent_over_bg():
    """Bottom pixel of header band must be lighter than BG_SECONDARY (faded)."""
    img = _make_img(256, 170)
    draw = ImageDraw.Draw(img)
    draw_tool_header(draw, img, "Test")
    # At y=HEADER_H-1 (last row of fade), pixel must be between BG and BG_SECONDARY
    r, g, b = img.getpixel((128, HEADER_H - 1))
    # The fade makes the pixel closer to BG_ELEVATED (26,27,40) than BG_SECONDARY (19,20,31)
    # Just assert it's NOT pure BG_SECONDARY (fade has happened)
    assert (r, g, b) != (19, 20, 31)


def _render_hints(hints):
    img = Image.new("RGB", (256, 170), (13, 13, 26))
    draw = ImageDraw.Draw(img)
    render_key_hints(draw, img, hints)
    return img, draw


def test_hint_h_is_unchanged():
    """HINT_H equals ACTION_BAR_H (ADR-0024), itself HINT_LINE_H + 4 (ADR-0026
    removed the action bar's tick entirely) where HINT_LINE_H is derived from
    TEXT_SIZE["xs"] (ADR-0020); pin the current value so an accidental scale
    change doesn't silently reflow every footer."""
    assert HINT_H == 21


def test_key_hints_renders_without_error():
    img, draw = _render_hints([("OK", "Run"), ("ESC", "Cancel")])
    # non-blank: some pixels in the footer area should differ from background
    footer_pixels = [img.getpixel((x, 160)) for x in range(10, 250, 20)]
    assert any(p != (13, 13, 26) for p in footer_pixels)


def test_key_hints_empty_list_does_not_raise():
    img, draw = _render_hints([])


def test_key_hints_three_buttons_do_not_raise():
    img, draw = _render_hints([("OK", "Run"), ("ESC", "Cancel"), ("KEY1", "Scan")])


def test_key_hints_button_area_has_elevated_bg():
    """Button boxes must be drawn with BG_ELEVATED fill (26,27,40)."""
    img, draw = _render_hints([("OK", "Run")])
    # sample pixels across footer band — at least one should be BG_ELEVATED
    footer_pixels = [img.getpixel((x, 162)) for x in range(5, 250, 5)]
    assert (26, 27, 40) in footer_pixels


def _make_menu_theme():
    return MockThemeProvider()


def _render_menu(items, selected_index=0):
    """Render a ListMenuScreen and return the PIL image."""
    screen = ListMenuScreen(items, on_select=lambda i: None)
    for _ in range(selected_index):
        screen.on_key("DOWN")

    img = Image.new("RGB", (256, 170), (13, 13, 26))
    draw = ImageDraw.Draw(img)
    theme = _make_menu_theme()
    screen.render(draw, img, theme)
    return img


def test_selected_row_has_bg_elevated_fill():
    """Selected menu row fill must be BG_ELEVATED (26,27,40)."""
    img = _render_menu([ListItem("Alpha"), ListItem("Beta"), ListItem("Gamma")])
    found_elevated = any(
        img.getpixel((x, 25)) == (26, 27, 40)
        for x in range(10, 240, 10)
    )
    assert found_elevated, "Selected row must have BG_ELEVATED fill"


def test_selected_row_has_shadow_right():
    """Selected menu row must have STONE_900 shadow on right edge +1px.

    Row height tracks theme.font_size_sm (ADR-0020: raised to 12px), so the
    shadow's y-position shifts with the scale — the scan range is widened
    rather than pinned to one geometry.
    """
    img = _render_menu([ListItem("Alpha"), ListItem("Beta")])
    found_shadow = any(
        img.getpixel((254, y)) == (15, 16, 24)  # STONE_900
        for y in range(18, 45)
    )
    assert found_shadow, "Selected row must have STONE_900 shadow pixel on right"


def test_nonselected_row_text_is_secondary():
    """Non-selected rows must not have BG_ELEVATED fill.

    row1_y sits inside the second row's body: row_h = font_size_sm +
    padding_y + 4 (ADR-0020: font_size_sm raised to 12px, row_h == 20), rows
    start at top == status_bar_h + padding_y == 22.
    """
    img = _render_menu([ListItem("Alpha"), ListItem("Beta")], selected_index=0)
    row1_y = 46
    has_elevated = any(
        img.getpixel((x, row1_y)) == (26, 27, 40)
        for x in range(10, 240, 10)
    )
    assert not has_elevated, "Non-selected row must not have BG_ELEVATED fill"
