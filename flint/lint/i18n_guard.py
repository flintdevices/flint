"""i18n_guard — CI check: migrated files must translate user-visible text.

Files listed in ``flint/lint/i18n_migrated.txt`` may not pass a bare string
literal as ``label=``, ``title=`` or ``module_name=``; wrap it in ``tr()`` (or
``N_()`` for a marker). This is a heuristic ratchet: migrating a file means
adding it to the list, so it can never regress. Empty strings are allowed.
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).parent.parent.parent
_MIGRATED_FILE = Path(__file__).parent / "i18n_migrated.txt"
_TEXT_KWARGS = frozenset({"label", "title", "module_name"})


def _load_migrated(migrated_file: Path) -> list[str]:
    if not migrated_file.exists():
        return []
    return [
        line.strip()
        for line in migrated_file.read_text().splitlines()
        if line.strip() and not line.startswith("#")
    ]


def _check_file(path: Path) -> list[str]:
    try:
        tree = ast.parse(path.read_text(), filename=str(path))
    except SyntaxError:
        return []
    violations: list[str] = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.keyword) and node.arg in _TEXT_KWARGS):
            continue
        value = node.value
        if isinstance(value, ast.Constant) and isinstance(value.value, str) and value.value.strip():
            violations.append(
                f"line {value.lineno}: {node.arg}={value.value!r} is a bare literal — wrap it in tr()"
            )
    return violations


def main(repo_root: Path | None = None, migrated_file: Path | None = None) -> int:
    root = repo_root or _REPO_ROOT
    failed: list[str] = []
    for rel in _load_migrated(migrated_file or _MIGRATED_FILE):
        path = root / rel
        if not path.exists():
            failed.append(f"  {rel}: listed in i18n_migrated.txt but not found")
            continue
        failed.extend(f"  {rel}: {v}" for v in _check_file(path))
    if failed:
        print("[i18n-guard] FAIL — untranslated user-visible text in migrated files:")
        print("\n".join(failed))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
