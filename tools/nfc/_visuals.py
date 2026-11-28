"""Shared visual layer of the NFC tool screens: the "put a tag on the reader"
wait, and actionable error guidance. Drawing helpers only; no HAL access."""
from __future__ import annotations

import time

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
        return "No tag found", ["Place the tag flat on the reader,", "centered, and hold it still.", "Then press OK to retry."]
    if "not an emv" in text:
        return "Not a bank card", ["This tag does not speak EMV.", "Try a contactless bank card,", "then press OK."]
    if "read-only" in text or "locked" in text:
        return "Tag is locked", ["This tag cannot be written.", "Use a blank NTAG/Ultralight tag."]
    return "Something went wrong", [(error or "Unknown error")[:36], "Check the module and press OK."]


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
        c.text((tx, by + 10), f"{left}s left", font=small, fill=t.muted)


def draw_error(c, img, t, rect, error: "str | None") -> None:
    x, y, w, h = rect
    headline, tips = error_tips(error)
    draw_alert(img, (x, y, x + w, y + 18), headline, draw=c, variant="error")
    small = _default_font(t.font_size_xs)
    for i, tip in enumerate(tips):
        c.text((x, y + 26 + i * 13), tip, font=small, fill=t.muted)
