"""Pseudo-locale for finding text overflow without a real translation.

Every letter is swapped for an accented look-alike and the text is padded by
~40% (real translations routinely run 30-50% longer than English), with
``{placeholders}`` left intact. Enable with ``FLINT_PSEUDO_LOCALE=1``.
"""
from __future__ import annotations

import gettext
import re

PSEUDO_LANGUAGE = "pseudo"
EXPANSION = 0.4

_PLACEHOLDER = re.compile(r"(\{[^{}]*\})")
_MAP = str.maketrans(
    "AEIOUaeiouCcNnYyUuAaEeIiOo",
    "ÀÉÎÕÜàéîõüÇçÑñÝýÛûÂâÊêÏïÔô",
)


def pseudolocalize(text: str) -> str:
    if not text.strip():
        return text
    parts = _PLACEHOLDER.split(text)
    out = "".join(p if _PLACEHOLDER.fullmatch(p) else p.translate(_MAP) for p in parts)
    pad = max(1, round(len(text) * EXPANSION))
    return out + "~" * pad


class PseudoTranslations(gettext.NullTranslations):
    def gettext(self, message: str) -> str:
        return pseudolocalize(message) if message else message

    def pgettext(self, context: str, message: str) -> str:
        return pseudolocalize(message)

    def ngettext(self, msgid1: str, msgid2: str, n: int) -> str:
        return pseudolocalize(msgid1 if n == 1 else msgid2)
