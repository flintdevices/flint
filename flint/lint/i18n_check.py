"""i18n_check — catalogs must be in sync with the source.

Fails (exit 1) when:
  * the committed flint.pot is stale (differs from a fresh extraction);
  * a language catalog lacks a source message, or keeps one the source no longer has;
  * a catalog has obsolete (#~) or fuzzy entries (run ``make i18n-update``, then
    review the fuzzy ones);
  * a translation uses a {placeholder} its source message does not have
    (``str.format`` would raise at runtime).

Untranslated entries never fail: English is the accepted fallback.
``--status`` prints per-language coverage and always exits 0.
"""
from __future__ import annotations

import argparse
import re
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from babel.messages.catalog import Catalog, Message

_REPO_ROOT = Path(__file__).parent.parent.parent
_LOCALE_DIR = _REPO_ROOT / "flint" / "locale"
_PLACEHOLDER = re.compile(r"\{[^{}]*\}")
_MessageID = str | tuple[str, ...] | list[str]
_MessageKeyID = str | tuple[str, ...]
_MessageKey = tuple[str | None, _MessageKeyID]


def _load(path: Path) -> Catalog:
    from babel.messages.pofile import read_po

    with open(path, "rb") as fh:
        return read_po(fh)


def _messages(catalog: Catalog) -> dict[_MessageKey, Message]:
    messages: dict[_MessageKey, Message] = {}
    for message in catalog:
        if message.id:
            msgid = message.id if isinstance(message.id, str) else tuple(message.id)
            messages[(message.context, msgid)] = message
    return messages


def _label(key: _MessageKey) -> str:
    context, msgid = key
    text = msgid if isinstance(msgid, str) else " | ".join(msgid)
    return f"[{context}] {text!r}" if context else repr(text)


def _forms(value: _MessageID | None) -> tuple[str, ...]:
    if value is None:
        return ("",)
    return (value,) if isinstance(value, str) else tuple(value)


def _placeholders(texts: tuple[str, ...]) -> set[str]:
    return {placeholder for text in texts for placeholder in _PLACEHOLDER.findall(text)}


def _is_translated(message: Message) -> bool:
    return all(form.strip() for form in _forms(message.string))


@dataclass
class _Status:
    language: str
    total: int
    translated: int
    fuzzy: int


def _check_catalog(
    language: str, source_keys: set[_MessageKey], catalog: Catalog
) -> tuple[list[str], _Status]:
    problems: list[str] = []
    own = _messages(catalog)
    for key in sorted(source_keys - own.keys(), key=repr):
        problems.append(f"{language}: missing {_label(key)} (run make i18n-update)")
    for key in sorted(own.keys() - source_keys, key=repr):
        problems.append(f"{language}: no longer in source {_label(key)} (run make i18n-update)")
    if catalog.obsolete:
        problems.append(
            f"{language}: {len(catalog.obsolete)} obsolete entries (run make i18n-update)"
        )

    fuzzy = translated = 0
    for key, message in own.items():
        if message.fuzzy:
            if key in source_keys:
                fuzzy += 1
            problems.append(
                f"{language}: fuzzy {_label(key)} — review the translation, then drop the flag"
            )
            continue
        if key in source_keys and _is_translated(message):
            translated += 1
        extra = _placeholders(_forms(message.string)) - _placeholders(_forms(message.id))
        if extra:
            problems.append(
                f"{language}: {_label(key)} uses {sorted(extra)} which the source does not have"
            )
    return problems, _Status(language, len(source_keys), translated, fuzzy)


def _fresh_template(fresh_pot: Path | None) -> tuple[Path, tempfile.TemporaryDirectory | None]:
    if fresh_pot is not None:
        return fresh_pot, None
    from flint.lint.i18n_extract import extract

    tmp = tempfile.TemporaryDirectory()
    out = Path(tmp.name) / "fresh.pot"
    extract(out)
    return out, tmp


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check translation catalogs against the source.")
    parser.add_argument("--locale-dir", type=Path, default=_LOCALE_DIR)
    parser.add_argument(
        "--fresh-pot", type=Path, default=None, help="use this template instead of extracting (tests)"
    )
    parser.add_argument("--status", action="store_true", help="print coverage; exit 0")
    args = parser.parse_args(argv)

    fresh_path, tmp = _fresh_template(args.fresh_pot)
    try:
        source_keys = set(_messages(_load(fresh_path)))
        problems: list[str] = []
        statuses: list[_Status] = []

        committed = args.locale_dir / "flint.pot"
        if not committed.exists():
            problems.append("flint.pot is missing (run make i18n-extract)")
        else:
            committed_keys = set(_messages(_load(committed)))
            for key in sorted(source_keys - committed_keys, key=repr):
                problems.append(
                    f"flint.pot is stale: missing {_label(key)} (run make i18n-extract)"
                )
            for key in sorted(committed_keys - source_keys, key=repr):
                problems.append(
                    f"flint.pot is stale: still has {_label(key)} (run make i18n-extract)"
                )

        for po in sorted(args.locale_dir.glob("*/LC_MESSAGES/flint.po")):
            found, status = _check_catalog(po.parent.parent.name, source_keys, _load(po))
            problems.extend(found)
            statuses.append(status)
    finally:
        if tmp is not None:
            tmp.cleanup()

    if args.status:
        for status in statuses:
            pct = round(100 * status.translated / status.total) if status.total else 100
            print(
                f"{status.language:<10} {status.translated}/{status.total} "
                f"({pct}%)  fuzzy={status.fuzzy}"
            )
        if not statuses:
            print("no language catalogs yet")
        return 0

    if problems:
        print("[i18n-check] FAIL — catalogs are out of sync with the source:")
        for problem in problems:
            print(f"  {problem}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
