"""Configurable font loader for pixie.

Call ``configure()`` once at startup to point pixie at TTF files on disk.
Four font roles are supported:
- regular (body/menu): ``load_font()``
- bold (selected items, section labels): ``load_bold_font()``
- display (headers, large titles): ``load_display_font()``
- fallback (glyphs the regular/bold/display font has no coverage for, e.g.
  CJK/Hangul): ``load_fallback_font()``, consumed by ``render_text_with_fallback()``.

If a role is unconfigured, its load function falls back to the next role
down: display → bold → regular → PIL built-in. The fallback role has no
such chain — an unconfigured or missing fallback font yields ``None``, and
callers draw with the primary font only (see ``render_text_with_fallback``).
"""
from __future__ import annotations

from PIL import ImageFont

_ttf_path: str | None = None
_icon_ttf_path: str | None = None
_bold_ttf_path: str | None = None
_display_ttf_path: str | None = None
_fallback_ttf_path: str | None = None
_fallback_ttf_index: int = 0

# Unicode blocks the primary font (JetBrains Mono) has no coverage for —
# CJK ideographs, Hiragana/Katakana and Hangul. Classifying by codepoint
# range (rather than querying the font for glyph coverage, which Pillow has
# no API for — a missing glyph still returns the notdef box, not an error)
# is enough to route these runs to the fallback font.
_FALLBACK_RANGES: tuple[tuple[int, int], ...] = (
    (0x1100, 0x11FF),    # Hangul Jamo
    (0x2E80, 0x2EFF),    # CJK Radicals Supplement
    (0x2F00, 0x2FDF),    # Kangxi Radicals
    (0x3000, 0x303F),    # CJK Symbols and Punctuation
    (0x3040, 0x309F),    # Hiragana
    (0x30A0, 0x30FF),    # Katakana
    (0x3130, 0x318F),    # Hangul Compatibility Jamo
    (0x3190, 0x319F),    # Kanbun
    (0x31C0, 0x31EF),    # CJK Strokes
    (0x3200, 0x32FF),    # Enclosed CJK Letters and Months
    (0x3300, 0x33FF),    # CJK Compatibility
    (0x3400, 0x4DBF),    # CJK Unified Ideographs Extension A
    (0x4E00, 0x9FFF),    # CJK Unified Ideographs
    (0xAC00, 0xD7A3),    # Hangul Syllables
    (0xF900, 0xFAFF),    # CJK Compatibility Ideographs
    (0xFF00, 0xFFEF),    # Halfwidth and Fullwidth Forms
    (0x20000, 0x2FA1F),  # CJK Unified Ideographs Extension B..F / Compat Supplement
)

# Force plain per-character shaping, no OpenType GSUB/GPOS features. Without
# this, Pillow silently switches to the raqm layout engine whenever libraqm
# is present on the host, which applies JetBrains Mono's programming
# ligatures — "<=" renders as a single "≤" glyph, "!=" as "≠", "->" as "→",
# and so on. That is wrong twice over here: it changes what raw tool output
# (captured payloads, thresholds, comparisons) actually displays, and it
# breaks the fixed-width column alignment a monospace terminal UI depends
# on. Whether this bug is visible depends on whether libraqm happens to be
# installed on a given machine — BASIC makes rendering deterministic across
# dev/CI/device regardless.
BASIC_LAYOUT: ImageFont.Layout = ImageFont.Layout.BASIC


# Opening a TTF costs ~1.3 ms on a Pi Zero-class CPU and used to happen on every
# draw call -- 180 opens in 30 frames of the home screen, ~8 ms of a ~58 ms
# frame. Fonts are immutable for our purposes, so each (role, size) is opened
# once. configure() drops the cache so a host that re-points the TTFs gets
# fresh fonts. Rendering happens on one thread (the UI loop), and every
# FreeType call holds the GIL anyway, so sharing the objects is safe.
_cache: dict[tuple[str, int], ImageFont.ImageFont | ImageFont.FreeTypeFont] = {}

# Separate from _cache: a missing/unconfigured fallback font is a valid,
# stable result (None) that must stay cached too, so repeated draws of CJK
# text don't retry opening a 19 MB TTC that is known absent on this host.
_fallback_cache: dict[int, ImageFont.FreeTypeFont | None] = {}


def configure(
    ttf: str | None = None,
    icon_ttf: str | None = None,
    bold_ttf: str | None = None,
    display_ttf: str | None = None,
    fallback_ttf: str | None = None,
    fallback_ttf_index: int = 0,
) -> None:
    """Set TTF paths for all font roles. Pass None to reset a role to fallback.

    ``fallback_ttf`` is opened lazily (on first draw that needs it, never
    here) — see ``load_fallback_font``. ``fallback_ttf_index`` selects a face
    inside a TrueType Collection (``.ttc``) such as Noto Sans CJK, which
    bundles one face per script variant (SC/TC/JP/KR/HK) in a single file —
    see ``pixie.font.cjk_face_index()`` for the per-language mapping.
    """
    global _ttf_path, _icon_ttf_path, _bold_ttf_path, _display_ttf_path
    global _fallback_ttf_path, _fallback_ttf_index
    _ttf_path = ttf
    _icon_ttf_path = icon_ttf
    _bold_ttf_path = bold_ttf
    _display_ttf_path = display_ttf
    _fallback_ttf_path = fallback_ttf
    _fallback_ttf_index = fallback_ttf_index
    _cache.clear()
    _fallback_cache.clear()


def _open(path: str | None, size: int, index: int = 0) -> ImageFont.FreeTypeFont | None:
    if not path:
        return None
    try:
        return ImageFont.truetype(path, size, index=index, layout_engine=BASIC_LAYOUT)
    except Exception:
        return None


def load_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    """Return the regular body font at *size* pixels. Never raises."""
    key = ("regular", size)
    font = _cache.get(key)
    if font is None:
        font = _open(_ttf_path, size) or ImageFont.load_default()
        _cache[key] = font
    return font


def load_bold_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    """Return the bold font at *size* pixels, falling back to regular."""
    key = ("bold", size)
    font = _cache.get(key)
    if font is None:
        font = _open(_bold_ttf_path, size) or load_font(size)
        _cache[key] = font
    return font


def load_display_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    """Return the display/header font at *size* pixels, falling back to bold then regular."""
    key = ("display", size)
    font = _cache.get(key)
    if font is None:
        font = _open(_display_ttf_path, size) or load_bold_font(size)
        _cache[key] = font
    return font


def load_icon_font(size: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    """Return the icon font at *size* pixels, falling back to regular."""
    key = ("icon", size)
    font = _cache.get(key)
    if font is None:
        font = _open(_icon_ttf_path, size) or load_font(size)
        _cache[key] = font
    return font


def load_fallback_font(size: int) -> ImageFont.FreeTypeFont | None:
    """Return the CJK/glyph-fallback font at *size* pixels, or None.

    None means "no usable fallback" — unconfigured, or the TTF/TTC file is
    absent on this host (emulator, an image without fonts-noto-cjk). Callers
    must degrade to drawing with the primary font in that case. The result,
    including None, is cached per size so a missing font is not re-opened
    on every frame.
    """
    if size not in _fallback_cache:
        _fallback_cache[size] = _open(_fallback_ttf_path, size, index=_fallback_ttf_index)
    return _fallback_cache[size]


# Noto Sans CJK ships SC/TC/JP/KR/HK as separate faces inside one .ttc.
# Measured in the CJK font spike (#200) on a real NotoSansCJK-Regular.ttc:
# index 1 is the Korean face, index 2 the Simplified Chinese face. TC/HK/JP
# are not yet confirmed against a real device — mapped to the spike's only
# verified indices (SC) rather than guessed, until someone checks a real TTC
# (e.g. `fc-query` or a glyph-shape comparison) and updates this table.
CJK_FACE_INDEX: dict[str, int] = {
    "ko": 1,
    "ko_KR": 1,
    "zh": 2,
    "zh_CN": 2,
    "zh_Hans": 2,
    # Unverified — placeholder, see docstring above.
    "zh_TW": 2,
    "zh_Hant": 2,
    "ja": 2,
    "ja_JP": 2,
}


def cjk_face_index(language: str) -> int:
    """TTC face index for *language* in a Noto Sans CJK collection.

    Falls back to the SC face (index 2) for anything unrecognized — wrong
    stylistic shapes are a cosmetic risk, not a missing-glyph one, since all
    CJK faces in the collection share the same Unicode coverage.
    """
    return CJK_FACE_INDEX.get(language, 2)


def needs_fallback(ch: str) -> bool:
    """True if *ch* falls in a Unicode block the primary font has no coverage for."""
    cp = ord(ch)
    for lo, hi in _FALLBACK_RANGES:
        if lo <= cp <= hi:
            return True
    return False


def split_runs(text: str) -> list[tuple[str, bool]]:
    """Group *text* into consecutive runs sharing the same fallback need.

    ``"SSID: 无线网络 OK"`` -> ``[("SSID: ", False), ("无线网络", True), (" OK", False)]``.
    """
    if not text:
        return [(text, False)]
    runs: list[tuple[str, bool]] = []
    start = 0
    current_fallback = needs_fallback(text[0])
    for i in range(1, len(text)):
        fb = needs_fallback(text[i])
        if fb != current_fallback:
            runs.append((text[start:i], current_fallback))
            start = i
            current_fallback = fb
    runs.append((text[start:], current_fallback))
    return runs


def resolve_fallback(font: object) -> ImageFont.FreeTypeFont | None:
    """Return the fallback font matching *font*'s pixel size, or None.

    *font* is expected to be a Pillow ``FreeTypeFont`` (has a ``size``
    attribute); any object without one (PIL's bitmap default font, a test
    double) has no matching fallback size, so this returns None.
    """
    size = getattr(font, "size", None)
    if size is None:
        return None
    return load_fallback_font(int(size))


def render_text_with_fallback(
    draw: object,
    xy: tuple[float, float],
    text: str,
    fill: object = None,
    font: object = None,
    fallback_font: object = None,
    **kw: object,
) -> None:
    """Draw *text* on *draw*, routing CJK runs to *fallback_font*.

    *draw* is anything with Pillow's ``text(xy, text, fill, font, **kw)``
    and ``textlength(text, font)`` signatures (a raw ``ImageDraw.Draw``, or
    any object that proxies to one). Pure-Latin text costs nothing extra:
    a single ``draw.text()`` call, same as before this existed.
    """
    if fallback_font is None or font is None:
        draw.text(xy, text, fill=fill, font=font, **kw)  # type: ignore[attr-defined]
        return
    runs = split_runs(text)
    if len(runs) == 1 and not runs[0][1]:
        draw.text(xy, text, fill=fill, font=font, **kw)  # type: ignore[attr-defined]
        return
    x, y = xy
    for run_text, is_fallback in runs:
        if not run_text:
            continue
        use_font = fallback_font if is_fallback else font
        draw.text((x, y), run_text, fill=fill, font=use_font, **kw)  # type: ignore[attr-defined]
        x += draw.textlength(run_text, font=use_font)  # type: ignore[attr-defined]
