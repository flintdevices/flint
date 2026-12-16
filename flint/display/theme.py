"""Design-system tokens and font loading for the flint display layer.

Token constants now live in ``pixie.tokens`` — this module re-exports them for
backward compatibility.  Font loading is delegated to ``pixie.font`` after
pointing it at flint's assets directory.

Drawing primitives (draw_button, draw_badge, draw_card, draw_alert) live in
flint.ui.primitives — the UI layer, not the display layer.
"""
from __future__ import annotations

import os

from PIL import ImageFont

# ---------------------------------------------------------------------------
# Re-export all tokens from pixie.tokens (single source of truth)
# ---------------------------------------------------------------------------

from pixie.tokens import (  # noqa: F401  (re-export)
    VOID, BG_PRIMARY, BG_SECONDARY, BG_ELEVATED,
    STONE_900, STONE_800, STONE_700, STONE_600, STONE_500,
    STONE_400, STONE_300, STONE_200, STONE_100, STONE_050,
    CYAN_500, CYAN_400, CYAN_300, CYAN_600, CYAN_700,
    FLIPPER_BG, FLIPPER_FG, FLIPPER_ACCENT, FLIPPER_MUTED, FLIPPER_STATUS,
    EINK_INK, EINK_PAPER,
    SUCCESS, WARNING, ERROR, INFO,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_ACCENT, TEXT_INVERSE,
    SPACE, TEXT_SIZE,
)

# ---------------------------------------------------------------------------
# Font loading — configure pixie.font with flint's asset paths
# ---------------------------------------------------------------------------

def _resolve_font_dir() -> str:
    candidate = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "assets", "fonts"))
    if os.path.isdir(candidate):
        return candidate
    src = "/opt/flint/flint/assets/fonts"
    if os.path.isdir(src):
        return src
    return candidate


_ASSETS_FONT_DIR = _resolve_font_dir()


def _font_path(filename: str) -> str | None:
    path = os.path.join(_ASSETS_FONT_DIR, filename)
    return path if os.path.isfile(path) else None


def _find_icon_ttf() -> str | None:
    try:
        entries = sorted(os.listdir(_ASSETS_FONT_DIR))
    except OSError:
        return None
    for name in entries:
        low = name.lower()
        if low.startswith("fa-") and low.endswith(".ttf"):
            return os.path.join(_ASSETS_FONT_DIR, name)
    for name in entries:
        low = name.lower()
        if "icon" in low and low.endswith(".ttf"):
            return os.path.join(_ASSETS_FONT_DIR, name)
    return None


_ICON_TTF_PATH: str | None = _find_icon_ttf()

_JBM_REGULAR_TTF = _font_path("JetBrainsMono-Regular.ttf")
_JBM_BOLD_TTF    = _font_path("JetBrainsMono-Bold.ttf")

_SYSTEM_FONTS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
]


def _fallback_text_ttf() -> str | None:
    for path in _SYSTEM_FONTS:
        if os.path.isfile(path):
            return path
    return None


_REGULAR_TTF = _JBM_REGULAR_TTF or _fallback_text_ttf()
_BOLD_TTF    = _JBM_BOLD_TTF or _REGULAR_TTF

# CJK glyph fallback (issue #202): JetBrains Mono has no CJK coverage, so
# zh/ko text would render as tofu without a fallback font. The CardputerZero
# image ships Noto Sans CJK; other hosts (emulator, other images) simply
# don't have it, and pixie.font.load_fallback_font() degrades to None, which
# every draw path already treats as "no fallback available" (draw with the
# primary font, same as before this existed).
_CJK_FONTS = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
]


def _find_cjk_fallback_ttf() -> str | None:
    for path in _CJK_FONTS:
        if os.path.isfile(path):
            return path
    return None


_CJK_FALLBACK_TTF: str | None = _find_cjk_fallback_ttf()

# Wire pixie.font to flint's named font slots.
import pixie.font as _pf  # noqa: E402
_pf.configure(
    ttf=_REGULAR_TTF,
    bold_ttf=_BOLD_TTF,
    display_ttf=_BOLD_TTF,
    icon_ttf=_ICON_TTF_PATH,
    fallback_ttf=_CJK_FALLBACK_TTF,
)

# Expose resolved path for tests and diagnostics
_TTF_PATH: str | None = _REGULAR_TTF

# ---------------------------------------------------------------------------
# CJK fallback: re-point the Noto Sans CJK TTC face on language switch, and
# pre-warm it off the render thread (issue #204).
#
# load_fallback_font() already opens lazily (first draw that needs it), but
# that still means the very first CJK frame pays the cold-open cost (~165 ms
# on cpz — see #204) on the main render thread. Pre-warming in a worker
# thread right after a CJK language is selected moves that cost off the
# critical path; by the time a screen actually draws CJK text the font is
# already cached.
# ---------------------------------------------------------------------------
import threading  # noqa: E402

from flint.core.i18n import on_language_changed  # noqa: E402

_FALLBACK_PREWARM_SIZES = (TEXT_SIZE["xs"], TEXT_SIZE["sm"], TEXT_SIZE["md"], TEXT_SIZE["lg"])


def _prewarm_fallback_font() -> None:
    for size in _FALLBACK_PREWARM_SIZES:
        _pf.load_fallback_font(size)


def _on_language_changed(language: str) -> None:
    if not _CJK_FALLBACK_TTF:
        return  # nothing to re-point or pre-warm on this host
    index = _pf.cjk_face_index(language) if language in _pf.CJK_FACE_INDEX else 0
    _pf.configure(
        ttf=_REGULAR_TTF,
        bold_ttf=_BOLD_TTF,
        display_ttf=_BOLD_TTF,
        icon_ttf=_ICON_TTF_PATH,
        fallback_ttf=_CJK_FALLBACK_TTF,
        fallback_ttf_index=index,
    )
    if language in _pf.CJK_FACE_INDEX:
        threading.Thread(target=_prewarm_fallback_font, daemon=True).start()


on_language_changed(_on_language_changed)


def _load_font_px(px: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    candidates = ([_REGULAR_TTF] if _REGULAR_TTF else []) + _SYSTEM_FONTS
    for path in candidates:
        try:
            # BASIC layout: no raqm ligature substitution — see pixie.font.BASIC_LAYOUT.
            return ImageFont.truetype(path, px, layout_engine=_pf.BASIC_LAYOUT)
        except Exception:
            pass
    return ImageFont.load_default()


def load_icon_font(px: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    """Return the icon font at *px* size."""
    if _ICON_TTF_PATH:
        try:
            return ImageFont.truetype(_ICON_TTF_PATH, px, layout_engine=_pf.BASIC_LAYOUT)
        except Exception:
            pass
    return _load_font_px(px)


def load_font(size_key: str = "base") -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    """Return a font for *size_key* (one of TEXT_SIZE keys)."""
    px = TEXT_SIZE.get(size_key, TEXT_SIZE["base"])
    return _load_font_px(px)


# ---------------------------------------------------------------------------
# Pre-configured Theme using design tokens
# ---------------------------------------------------------------------------

def _make_default_theme() -> "Theme":  # type: ignore[name-defined]  # noqa: F821
    from flint.ui.theme import Theme  # local import avoids circular dependency
    return Theme(
        bg=BG_PRIMARY,
        fg=TEXT_PRIMARY,
        accent=CYAN_500,
        muted=TEXT_MUTED,
        status_bg=STONE_900,
        font_size_sm=TEXT_SIZE["sm"],
        font_size_md=TEXT_SIZE["lg"],
        font_size_lg=TEXT_SIZE["2xl"],
    )


THEME = _make_default_theme()
