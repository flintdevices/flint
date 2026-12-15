"""Shared visual layer of the NFC tool screens: the "put a tag on the reader"
wait, and actionable error guidance. Drawing helpers only; no HAL access."""
from __future__ import annotations

import time

from flint.core.i18n import tr
from flint.display.config import _default_font
from flint.display.theme import WARNING
from flint.ui.primitives import draw_alert
from pixie.widgets import CardGlyph, ProgressBar, RadarPulse

STEPS_H = 30

# What tags the hardware reads, in plain words (named once, here).
JARGON_NOTE = "NFC reads tags within ~3 cm"


def anim_phase(period_s: float = 1.4) -> float:
    """0..1 animation phase from the clock; never sleep() inside render()."""
    return (time.monotonic() % period_s) / period_s


def error_tips(error: "str | None") -> tuple[str, list[str]]:
    """(headline, tips) for an error string: what was tried, what to do next."""
    text = (error or "").lower()
    if "no iso-dep" in text or "no tag" in text:
        return tr("No tag found"), [
            tr("Place the tag flat on the reader,"),
            tr("centered, and hold it still."),
            tr("Then press OK to retry."),
        ]
    if "not an emv" in text:
        return tr("Not a bank card"), [
            tr("This tag does not speak EMV."),
            tr("Try a contactless bank card,"),
            tr("then press OK."),
        ]
    if "read-only" in text or "locked" in text:
        return tr("Tag is locked"), [
            tr("This tag cannot be written."),
            tr("Use a blank NTAG/Ultralight tag."),
        ]
    if "no nfc hardware" in text:
        return tr("No NFC hardware detected"), [
            tr("Check the NFC module and press OK."),
        ]
    return tr("Something went wrong"), [
        (error or tr("Unknown error"))[:36],
        tr("Check the module and press OK."),
    ]


def draw_waiting(c, img, t, rect, title: str, lines: list[str], *,
                 elapsed: "float | None" = None, timeout: float = 0.0, found: bool = False) -> None:
    """Card + radar on the left, plain-language instruction and a countdown bar on the right."""
    x, y, w, h = rect
    CardGlyph(found=found, phase=anim_phase()).render(c, img, (x, y + 4, 56, 36))
    RadarPulse(anim_phase(), color=t.accent, bg=t.bg).render(c, img, (x + 2, y + 42, 52, 40))
    tx = x + 68
    c.text((tx, y + 2), title, font=_default_font(t.font_size_md), fill=WARNING)
    small = _default_font(t.font_size_xs)
    for i, line in enumerate(lines):
        c.text((tx, y + 20 + i * 12), line, font=small, fill=t.fg)
    if elapsed is not None and timeout > 0:
        by = y + 20 + len(lines) * 12 + 6
        ProgressBar(elapsed / timeout, color=WARNING).render(c, img, (tx, by, w - 68, 8))
        left = max(0, int(timeout - elapsed + 0.999))
        c.text((tx, by + 10), tr("{n}s left").format(n=left), font=small, fill=t.muted)


def draw_card_status(c, img, t, rect, title: str, lines: list[str], *,
                      found: bool = False, title_color=None) -> tuple[int, int, int]:
    """Static card (round 32, 2026-12-02) + plain-language status, sized to
    fill most of the given rect -- no animation anywhere in it. A radar/
    circle animation at the very low frame rate a Mimic session needs to
    stay clear of reader timing (tools/nfc/nfc.py's `_EMULATE_UI_FPS`)
    looked broken/choppy rather than alive, and the old small icon-plus-
    caption corner left most of the screen blank; a Write-in-progress
    screen had the same two problems independent of any FPS cap. Keep
    `title` to a short word (it's drawn at `font_size_lg`) and `lines`
    short enough to fit the remaining width at `font_size_sm`. Used by the
    Read tab's wait state, the Write tab's in-progress and result states,
    and the Mimic tab's active state.

    Returns `(x, y, width)` of the text column right below the last line,
    so a caller with one more thing to draw there (Write's ProgressBar)
    doesn't have to redo this layout's math."""
    x, y, w, h = rect
    card_w = min(w * 2 // 5, 150)
    card_h = min(h, int(card_w / 1.56))
    card_w = int(card_h * 1.56)
    card_y = y + (h - card_h) // 2
    CardGlyph(found=found, phase=0.0).render(c, img, (x, card_y, card_w, card_h))
    tx = x + card_w + 14
    tw = (x + w) - tx
    ty = y + max(0, (h - (t.font_size_lg + 8 + len(lines) * (t.font_size_sm + 6))) // 2)
    c.text((tx, ty), title, font=_default_font(t.font_size_lg), fill=title_color or t.fg)
    ty += t.font_size_lg + 10
    small = _default_font(t.font_size_sm)
    for line in lines:
        c.text((tx, ty), line, font=small, fill=t.muted)
        ty += t.font_size_sm + 6
    return tx, ty, tw


def draw_error(c, img, t, rect, error: "str | None") -> None:
    x, y, w, h = rect
    headline, tips = error_tips(error)
    draw_alert(img, (x, y, x + w, y + 18), headline, draw=c, variant="error")
    small = _default_font(t.font_size_xs)
    for i, tip in enumerate(tips):
        c.text((x, y + 26 + i * 13), tip, font=small, fill=t.muted)
