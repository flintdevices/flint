"""Runtime translation (gettext, English text as msgid) — see ADR-0042.

    from flint.core.i18n import tr, N_

    label = tr("Scan")                 # translate at the point of use
    name = N_("Settings")              # class attribute: mark only, translate where read

A missing catalog or a missing msgid returns the English text, so partially
translated languages degrade gracefully.
"""
from __future__ import annotations

import gettext
import os
from pathlib import Path
from typing import Callable

import pixie.i18n as _pixie_i18n
from flint.core.pseudo_locale import PSEUDO_LANGUAGE, PseudoTranslations

DOMAIN = "flint"
DEFAULT_LANGUAGE = "en"
LOCALE_DIR = Path(__file__).resolve().parent.parent / "locale"

_catalog: gettext.NullTranslations = gettext.NullTranslations()
_language: str = DEFAULT_LANGUAGE

# Listeners notified after a language switch — e.g. flint.display.theme uses
# this to re-point the CJK fallback font's TTC face and pre-warm it, without
# flint.core (downstream of flint.display in the layer table) importing
# flint.display itself.
_language_listeners: list[Callable[[str], None]] = []


def on_language_changed(callback: Callable[[str], None]) -> None:
    """Register *callback* to run with the new language code after each set_language()."""
    _language_listeners.append(callback)


def set_language(code: str, locale_dir: Path | None = None) -> None:
    """Activate language *code* (e.g. ``"pt_BR"``) and point pixie at it."""
    global _catalog, _language
    base = locale_dir if locale_dir is not None else LOCALE_DIR
    if os.environ.get("FLINT_PSEUDO_LOCALE") == "1":
        code = PSEUDO_LANGUAGE
    if code == PSEUDO_LANGUAGE:
        _catalog = PseudoTranslations()
    else:
        _catalog = gettext.translation(
            DOMAIN, localedir=str(base), languages=[code], fallback=True
        )
    _language = code
    _pixie_i18n.set_translator(tr)
    for callback in _language_listeners:
        callback(_language)


def get_language() -> str:
    return _language


def tr(msgid: str) -> str:
    """Translate *msgid*. The empty string is never translated (gettext would
    return the catalog header for it)."""
    if not msgid:
        return msgid
    return _catalog.gettext(msgid)


def ptr(context: str, msgid: str) -> str:
    """Translate *msgid* in *context* (same English word, different meanings)."""
    return _catalog.pgettext(context, msgid)


def ntr(singular: str, plural: str, n: int) -> str:
    """Plural-aware translation. Format the result yourself: ``.format(n=n)``."""
    return _catalog.ngettext(singular, plural, n)


def N_(msgid: str) -> str:
    """Mark *msgid* for extraction without translating it."""
    return msgid


def available_languages(locale_dir: Path | None = None) -> list[str]:
    """``["en", ...]``: English plus every language with a compiled catalog."""
    base = locale_dir if locale_dir is not None else LOCALE_DIR
    found = sorted(
        p.parent.parent.name
        for p in base.glob(f"*/LC_MESSAGES/{DOMAIN}.mo")
    )
    return [DEFAULT_LANGUAGE, *found]
