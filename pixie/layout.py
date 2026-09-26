"""Row/header/footer heights derived from TEXT_SIZE, not hand-tuned literals.

(ADR-0020)

Before this module, heights like ``_ROW_H`` and ``HEADER_H`` were independent
literal constants hand-tuned by eye against one specific ``TEXT_SIZE``.
Raising a font size silently broke them — nothing tied the two together, and
only a visual check caught the clipping.

These helpers are a pure function of the requested pixel size, using a ratio
calibrated against the project's actual body font (JetBrains Mono) — not a
call to ``pixie.font.load_font()`` at runtime. That was tried first and
rejected: these heights are consumed as **module-level constants** by ~15
files (``HEADER_H``, ``_ROW_H``, ``HINT_H``, ...), each computed once at
first import. Pixie is host-agnostic — ``pixie.font.configure()`` may run
*after* one of those modules is first imported (host wiring order, a
tool-registry scan, or pixie's own test suite, which per ``pixie/CLAUDE.md``
never configures a TTF at all) — so a metrics call at import time can
silently freeze on the wrong (unconfigured, size-blind) fallback font. That
is the exact class of bug this module exists to remove, not reintroduce. A
calibrated ratio has no such dependency: it gives the same answer in every
environment, configured or not.

Two shapes, for two different use cases:

- ``text_row_height`` — full line height (ascent+descent proportion),
  for stacked text rows where lines must not visually collide: table rows,
  list rows, form rows, header/footer bars.
- ``glyph_height`` — tight glyph height, for compact controls that show a
  single short glyph inside a fixed-size box (e.g. a keyboard key), where
  full line-height padding would waste space nothing budgeted for.
"""
from __future__ import annotations

import math

# ascent+descent / font_px for JetBrains Mono Regular, measured at the sizes
# in pixie.tokens.TEXT_SIZE: 9->13 (1.44), 10->14 (1.40), 12->17 (1.42),
# 14->20 (1.43), 16->22 (1.38), 18->25 (1.39), 20->27 (1.35). Holds fairly
# steady across that range; 1.4 with ceil-rounding never under-allocates.
_LINE_HEIGHT_RATIO = 1.4

ROW_PAD = 1        # default breathing room for a single-line row (table/list/bar)
HINT_PAD = 0       # footer hint bar is tuned tighter than a regular row
HEADER_CHROME = 6  # gradient-fade band reserved below the header title text


def text_row_height(font_px: int, pad: int = ROW_PAD) -> int:
    """Height of one line of *font_px* text plus *pad* px of vertical padding."""
    return math.ceil(font_px * _LINE_HEIGHT_RATIO) + pad


def header_height(font_px: int, pad: int = ROW_PAD, chrome: int = HEADER_CHROME) -> int:
    """Height of the tool header strip: one text row plus the gradient-fade chrome."""
    return text_row_height(font_px, pad) + chrome


def glyph_height(font_px: int, pad: int = 2) -> int:
    """Tight height for a single glyph inside a compact control (e.g. a keyboard key).

    Measured bbox height for JetBrains Mono Regular tracks font_px almost
    exactly (within 1px) across the TEXT_SIZE range, so no ratio is needed.
    """
    return font_px + pad
