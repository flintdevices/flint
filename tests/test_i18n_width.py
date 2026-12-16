"""Stage 2 i18n guards: glyph coverage in every catalog + pseudo-locale."""
from __future__ import annotations

from pathlib import Path

import pytest
from fontTools.ttLib import TTFont

from flint.core import i18n
from flint.core.pseudo_locale import PSEUDO_LANGUAGE, pseudolocalize
from flint.display.theme import _CJK_FALLBACK_TTF, _REGULAR_TTF
from pixie.font import CJK_FACE_INDEX, cjk_face_index
from tests.test_action_bar_labels import _calls, _literals, label_width
from pixie.action_bar import LABEL_TEXT_MAX_W

_ROOT = Path(__file__).resolve().parent.parent
_PO_FILES = sorted((_ROOT / "flint" / "locale").glob("*/LC_MESSAGES/flint.po"))


def _is_cjk_catalog(po: Path) -> bool:
    return po.parent.parent.name in CJK_FACE_INDEX


def _po_strings(po: Path) -> list[str]:
    from babel.messages.pofile import read_po

    with po.open("rb") as fh:
        out: list[str] = []
        for m in read_po(fh):
            if not m.id:
                continue
            forms = m.string if isinstance(m.string, (tuple, list)) else (m.string,)
            out.extend(f for f in forms if f)
        return out


def _covered() -> set[int]:
    return set(TTFont(_REGULAR_TTF).getBestCmap())


def test_catalogs_exist():
    assert _PO_FILES


@pytest.mark.parametrize(
    "po", [p for p in _PO_FILES if not _is_cjk_catalog(p)], ids=lambda p: p.parent.parent.name
)
def test_every_translated_glyph_exists_in_the_font(po):
    cmap = _covered()
    missing = sorted(
        {ch for s in _po_strings(po) for ch in s if ch.isprintable() and ord(ch) not in cmap}
    )
    assert not missing, f"{po.parent.parent.name}: glyphs missing from JetBrains Mono: {missing}"


@pytest.mark.parametrize(
    "po", [p for p in _PO_FILES if _is_cjk_catalog(p)], ids=lambda p: p.parent.parent.name
)
def test_every_translated_cjk_glyph_exists_in_the_fallback_font(po):
    """CJK catalogs route through pixie's fallback font (ADR: per-glyph CJK
    fallback, #202), not JetBrains Mono — check coverage there instead.
    """
    if _CJK_FALLBACK_TTF is None:
        pytest.skip("fonts-noto-cjk not installed on this host")
    language = po.parent.parent.name
    cmap = _covered() | set(
        TTFont(_CJK_FALLBACK_TTF, fontNumber=cjk_face_index(language)).getBestCmap()
    )
    missing = sorted(
        {ch for s in _po_strings(po) for ch in s if ch.isprintable() and ord(ch) not in cmap}
    )
    assert not missing, f"{language}: glyphs missing from JetBrains Mono + CJK fallback: {missing}"


def test_pseudo_locale_glyphs_exist_in_the_font():
    cmap = _covered()
    sample = pseudolocalize("AEIOUaeiouCcNnYy Scan Settings")
    assert all(ord(c) in cmap for c in sample)


def test_pseudo_locale_keeps_placeholders_and_expands():
    out = pseudolocalize("Found {n} networks")
    assert "{n}" in out
    assert len(out) > len("Found {n} networks") * 1.3


def test_pseudo_language_is_selectable():
    try:
        i18n.set_language(PSEUDO_LANGUAGE)
        assert i18n.tr("Scan") != "Scan"
        assert i18n.tr("") == ""
    finally:
        i18n.set_language("en")


def test_pseudo_locale_exposes_action_bar_overflow():
    """Pseudo text is deliberately too wide; the check must be able to see it."""
    msgids = {lab for _, _, arg in _calls() for lab in _literals(arg)}
    assert any(label_width(pseudolocalize(m)) > LABEL_TEXT_MAX_W for m in msgids if m)
