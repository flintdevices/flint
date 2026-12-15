"""Extract translatable strings into a .pot — the single source of the keywords.

Used by ``make i18n-extract`` and by ``i18n-check`` so the committed template
and the freshness check can never disagree about what counts as a message.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).parent.parent.parent
DEFAULT_OUTPUT = _REPO_ROOT / "flint" / "locale" / "flint.pot"

# tr("x"), N_("x"), ptr("context", "x"), ntr("one", "many", n)
KEYWORDS = ("tr", "N_", "ptr:1c,2", "ntr:1,2")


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extract translatable strings.")
    parser.add_argument("-o", "--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    extract(args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
