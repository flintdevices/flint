"""key_hint_guard — CI check: tools must not spell KEY1…KEY5 as string literals.

KEY1–KEY5 are backend slot tokens (the number keys 4–8, ADR-0022). Tools bind
them through the ``pixie.keys`` constants and never show them as labels: the
text footer names physical keys (OK, ESC, TAB) and the action bar shows only
the action, positioned over its key.
Files in tools/key_hint_allowlist.txt are exempted (migration backlog).
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

_KEY_PATTERN = re.compile(r"KEY[1-5](?!\d)")

_REPO_ROOT = Path(__file__).parent.parent.parent
_TOOLS_DIR = _REPO_ROOT / "tools"
_ALLOWLIST_FILE = _TOOLS_DIR / "key_hint_allowlist.txt"


def _load_allowlist(allowlist_file: Path | None = None) -> frozenset[str]:
    path = allowlist_file or _ALLOWLIST_FILE
    if not path.exists():
        return frozenset()
    lines = path.read_text().splitlines()
    return frozenset(line.strip() for line in lines if line.strip() and not line.startswith("#"))


def _check_file(path: Path) -> list[str]:
    """Return violation strings for a single file. Empty list = clean."""
    try:
        tree = ast.parse(path.read_text(), filename=str(path))
    except SyntaxError:
        return []

    violations: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            match = _KEY_PATTERN.search(node.value)
            if match:
                token = match.group()
                violations.append(
                    f"line {node.lineno}: string {node.value!r} contains {token} — "
                    "bind pixie.keys constants; never show KEY1–KEY5 as a label"
                )
    return violations


def main(
    tools_dir: Path | None = None,
    allowlist_file: Path | None = None,
) -> int:
    t_dir = tools_dir or _TOOLS_DIR
    allowlist = _load_allowlist(allowlist_file)
    py_files = sorted(t_dir.rglob("*.py"))

    failed: list[tuple[str, list[str]]] = []
    skipped_count = 0

    for py_file in py_files:
        rel = str(py_file.relative_to(_REPO_ROOT))
        violations = _check_file(py_file)
        if not violations:
            continue
        if rel in allowlist:
            skipped_count += 1
        else:
            failed.append((rel, violations))

    if skipped_count:
        print(f"[key-hint-guard] {skipped_count} allowlisted file(s) skipped (migration backlog).")

    if failed:
        print("[key-hint-guard] FAIL — KEY1…KEY5 used as display labels:")
        for rel, violations in failed:
            for v in violations:
                print(f"  {rel}: {v}")
        print()
        print("  KEY1–KEY5 are backend slot tokens (keys 4–8, ADR-0022): bind pixie.keys constants, never show them as labels.")
        print("  Add to tools/key_hint_allowlist.txt only for existing backlog.")
        return 1

    total_checked = len(py_files) - skipped_count
    print(f"[key-hint-guard] OK — {total_checked} file(s) clean, {skipped_count} allowlisted.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
