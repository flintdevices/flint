"""Extract translatable strings into a .pot — the single source of the keywords.

Used by ``make i18n-extract`` and by ``i18n-check`` so the committed template
and the freshness check can never disagree about what counts as a message.
"""
from __future__ import annotations

import argparse
import sys
from typing import Any
from pathlib import Path

_REPO_ROOT = Path(__file__).parent.parent.parent
DEFAULT_OUTPUT = _REPO_ROOT / "flint" / "locale" / "flint.pot"

# tr("x"), N_("x"), ptr("context", "x"), ntr("one", "many", n)
KEYWORDS = ("tr", "N_", "ptr:1c,2", "ntr:1,2")


def yaml_messages(root: Path = _REPO_ROOT) -> list[str]:
    """User-visible strings of the shell-tool YAMLs under ``tools/``.

    Only fields that reach the screen: tool ``name``/``category`` and each
    param's ``label``/``description``. ``choices``, ``flags``, ``binary``,
    ``args_order`` and ``default`` are argv material and are never extracted.
    """
    import yaml

    found: list[Any] = []
    for path in sorted((root / "tools").rglob("*.yaml")):
        data = yaml.safe_load(path.read_text())
        if not isinstance(data, dict) or "binary" not in data:
            continue
        found += [data.get("name"), data.get("category")]
        for meta in (data.get("params") or {}).values():
            found += [meta.get("label"), meta.get("description")]
    return [m for m in dict.fromkeys(found) if isinstance(m, str) and m]


def _merge_yaml(output: Path, root: Path) -> None:
    from babel.messages.pofile import read_po, write_po

    with open(output, "rb") as fh:
        catalog = read_po(fh)
    for msgid in yaml_messages(root):
        if msgid not in catalog:
            catalog.add(msgid)
    with open(output, "wb") as fh:
        write_po(fh, catalog, no_location=True, sort_output=True, width=76)


def extract(output: Path, root: Path = _REPO_ROOT) -> None:
    """Write the template for the tree under *root* to *output*."""
    from babel.messages.frontend import CommandLineInterface

    argv = [
        "pybabel", "-q", "extract",
        "-F", str(root / "babel.cfg"),
        "--no-location", "--sort-output",
        "--project", "flint",
    ]
    for keyword in KEYWORDS:
        argv += ["-k", keyword]
    argv += ["-o", str(output), str(root)]
    status = CommandLineInterface().run(argv)
    if status:
        raise RuntimeError(f"pybabel extract failed with status {status}")
    _merge_yaml(output, root)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extract translatable strings.")
    parser.add_argument("-o", "--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    extract(args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
