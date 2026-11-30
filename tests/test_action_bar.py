"""Tests for pixie.action_bar — positional footer (ADR-0022)."""
from __future__ import annotations

from PIL import Image, ImageDraw

from pixie.action_bar import (
    ACTION_BAR_FONT_SIZE,
    ACTION_BAR_H,
    LABEL_MAX_W,
    SLOT_CENTERS,
    SLOT_W,
    _fit,
    label_width,
    render_action_bar,
    slot_centers,
)
from pixie.font import load_font
from pixie.key_hints import HINT_H


def _img(w=320, h=170):
    img = Image.new("RGB", (w, h), (0, 0, 0))
    return img, ImageDraw.Draw(img)


def test_slot_centers_match_vendor_guidance():
    assert SLOT_CENTERS == (49, 105, 161, 217, 273)


def test_slots_never_overlap_and_stay_on_screen():
    half = SLOT_W // 2
    spans = [(c - half, c + half - 1) for c in SLOT_CENTERS]
    for (_, a1), (b0, _) in zip(spans, spans[1:]):
        assert a1 < b0, "adjacent slots overlap"
    assert spans[0][0] >= 0 and spans[-1][1] < 320


def test_fits_in_the_standard_footer_reservation():
    """ADR-0023: the bar now deliberately reaches past the screens' standard
    4 px footer padding into content space (box 14px -> 20px). Every render
    path drawing this bar must reserve ACTION_BAR_H, not HINT_H, for its
    content area — this just pins the bar to its documented height.

    ADR-0024: HINT_H (the text-hint footer) was raised to the same total so
    the two footer kinds always reserve equal space."""
    assert ACTION_BAR_H == HINT_H


def test_tick_is_tall_enough_to_see():
    img, d = _img()
    render_action_bar(d, img, ["Save"])
    cx = SLOT_CENTERS[0]
    tick_rows = [y for y in range(170 - ACTION_BAR_H, 170) if img.getpixel((cx, y)) != (0, 0, 0)]
    # box bottom border + a tick of at least 5 px reaching the bottom edge
    # (ADR-0022: 3px was invisible on a real CardputerZero panel)
    assert 169 in tick_rows and len([y for y in tick_rows if y >= 165]) == 5


def test_slot_centers_scale_with_width():
    assert slot_centers(320) == SLOT_CENTERS
    assert slot_centers(640) == tuple(c * 2 for c in SLOT_CENTERS)


def test_fit_keeps_short_labels():
    m = ImageDraw.Draw(Image.new("1", (1, 1)))
    assert _fit(m, "Save", LABEL_MAX_W, load_font(ACTION_BAR_FONT_SIZE)) == "Save"


def test_fit_clips_long_labels_with_ellipsis():
    m = ImageDraw.Draw(Image.new("1", (1, 1)))
    font = load_font(ACTION_BAR_FONT_SIZE)
    out = _fit(m, "Configuration", LABEL_MAX_W, font)
    assert out.endswith("…")
    assert m.textlength(out, font=font) <= LABEL_MAX_W


def test_label_width_measures_text():
    assert 0 < label_width("Save") < label_width("Configuration")


def test_renders_only_in_footer_band():
    img, d = _img()
    render_action_bar(d, img, ["Delete", "Export", "Re-scan", "Monitor", "Confirm"])
    bbox = img.getbbox()
    assert bbox is not None
    assert bbox[1] >= 170 - ACTION_BAR_H


def test_unused_slots_still_draw_a_tick():
    img, d = _img()
    render_action_bar(d, img, ["Delete"])
    # last slot unused → only its tick, in the bottom tick rows
    cx = SLOT_CENTERS[-1]
    assert img.getpixel((cx, 169)) != (0, 0, 0)
    assert img.getpixel((cx, 170 - ACTION_BAR_H + 6)) == (0, 0, 0)


def test_none_entries_leave_gaps_and_extra_entries_are_ignored():
    img, d = _img()
    render_action_bar(d, img, [None, "Save", None, None, None, "Overflow"])
    cx1 = SLOT_CENTERS[0]
    assert img.getpixel((cx1, 170 - ACTION_BAR_H + 6)) == (0, 0, 0)


def test_eink_renders_without_crash():
    img, d = _img()
    render_action_bar(d, img, ["Save", "Delete"], eink=True)
