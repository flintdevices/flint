"""Design-system color, spacing and typography tokens for pixie.

This is the single source of truth for all raw token values. ``flint.display.theme``
re-exports everything from here so existing consumers keep working unchanged.
"""
from __future__ import annotations

# ---------------------------------------------------------------------------
# Color tokens
# ---------------------------------------------------------------------------

VOID          = (7,    8,   16)
BG_PRIMARY    = (13,  13,  26)
BG_SECONDARY  = (19,  20,  31)
BG_ELEVATED   = (26,  27,  40)

STONE_900 = (15,  16,  24)
STONE_800 = (22,  23,  34)
STONE_700 = (28,  29,  46)
STONE_600 = (37,  38,  56)
STONE_500 = (46,  48,  72)
STONE_400 = (58,  60,  84)
STONE_300 = (78,  80, 112)
STONE_200 = (120, 128, 160)
STONE_100 = (168, 174, 191)
STONE_050 = (212, 216, 232)

CYAN_500 = (0,   255, 204)
CYAN_400 = (51,  255, 214)
CYAN_300 = (102, 255, 224)
CYAN_600 = (0,   204, 163)
CYAN_700 = (0,   153, 119)

FLIPPER_BG     = (18,  12,  8)
FLIPPER_FG     = (255, 165,  0)
FLIPPER_ACCENT = (255, 200, 50)
FLIPPER_MUTED  = (120,  75, 10)
FLIPPER_STATUS = (10,   7,  4)

# E-ink chrome constants. Named by their visual result on the panel:
#   EINK_INK   → black on panel (bars, borders, text on a dark element)
#   EINK_PAPER → white on panel (text sitting on an EINK_INK background)
EINK_INK   = (0,   0,   0)
EINK_PAPER = (255, 255, 255)

SUCCESS = (0,   255, 157)
WARNING = (255, 184,   0)
ERROR   = (255,  59,  92)
INFO    = (0,   204, 255)

TEXT_PRIMARY   = (232, 234, 242)
TEXT_SECONDARY = (120, 128, 160)
TEXT_MUTED     = (78,   80, 112)
TEXT_ACCENT    = (0,   255, 204)
TEXT_INVERSE   = (7,     8,  16)

# ---------------------------------------------------------------------------
# Spacing tokens (4px base)
# ---------------------------------------------------------------------------

SPACE: dict[int, int] = {
    1: 4, 2: 8, 3: 12, 4: 16, 5: 20, 6: 24, 8: 32, 10: 40, 12: 48, 16: 64
}

# ---------------------------------------------------------------------------
# Shape tokens
# ---------------------------------------------------------------------------

FORM_RADIUS = 3  # border-radius shared by all form elements (val-boxes, buttons, toggle track)

# ---------------------------------------------------------------------------
# Font-size tokens
# ---------------------------------------------------------------------------

# ADR-0020: 12px is the floor for any text a user reads (M5Stack CardputerZero
# app guidelines). "xs" and "sm" used to sit below it (9px/10px) despite being
# pixie's primary sizes for compact body text — table cells (ScrollableTable),
# key hints, keyboard keys, form/detail rows — not just decorative badges.
# Both are raised to the floor; "base" was already compliant. The three keys
# are kept distinct (rather than collapsed into one) for call-site
# compatibility and so a future size hierarchy can reintroduce a gap between
# them without touching every consumer.
TEXT_SIZE: dict[str, int] = {
    "xs": 12, "sm": 12, "base": 12,
    "md": 14, "lg": 16, "xl": 20,
    "2xl": 24, "3xl": 32, "4xl": 40, "5xl": 56, "6xl": 64, "7xl": 80,
}
