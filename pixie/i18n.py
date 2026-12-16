"""Translation hook for pixie.

pixie must not import ``flint.*``, so it cannot own a catalog. Instead the host
points this hook at its translator (flint does it in ``set_language``); until
then every string is returned unchanged, which keeps pixie usable standalone.
"""
from __future__ import annotations

from collections.abc import Callable

Translator = Callable[[str], str]


def _identity(msgid: str) -> str:
    return msgid


_translator: Translator = _identity


def set_translator(fn: Translator | None) -> None:
    """Install the host translator. ``None`` restores the identity."""
    global _translator
    _translator = fn if fn is not None else _identity


def tr(msgid: str) -> str:
    """Translate *msgid*. The empty string is never translated (gettext would
    return the catalog header for it)."""
    if not msgid:
        return msgid
    return _translator(msgid)


def N_(msgid: str) -> str:
    """Mark *msgid* for extraction without translating it (class attributes,
    module constants). Translate at the point of use with ``tr()``."""
    return msgid
