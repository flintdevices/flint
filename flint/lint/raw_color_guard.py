"""raw_color_guard — CI check: tools/ must not use raw color constants.

Raw constants (TEXT_MUTED, CYAN_500, etc.) must be replaced with theme tokens
(_t.muted, _t.accent, etc.) so screens respect the active Theme.

Exceptions still allowed in tools/: SUCCESS, WARNING, ERROR, INFO, BG_ELEVATED.
Files in tools/raw_color_allowlist.txt are exempted (migration backlog).
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

DEPRECATED_NAMES: frozenset[str] = frozenset({
    "TEXT_MUTED",
    "TEXT_PRIMARY",
    "TEXT_SECONDARY",
    "TEXT_ACCENT",
    "TEXT_SIZE",
    "BG_PRIMARY",
    "BG_SECONDARY",
    "CYAN_500",
    "CYAN_400",
    "STONE_700",
    "STONE_800",
    "STONE_900",
    "VOID",
})

_REPO_ROOT = Path(__file__).parent.parent.parent
_TOOLS_DIR = _REPO_ROOT / "tools"
_ALLOWLIST_FILE = _TOOLS_DIR / "raw_color_allowlist.txt"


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
        # Catch explicit imports: from X import TEXT_MUTED, ...
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name in DEPRECATED_NAMES:
                    violations.append(
                        f"line {node.lineno}: import {alias.name} — "
                        f"use theme token instead (e.g. _t.muted / _t.fg / _t.accent)"
                    )
        # Catch bare name usage (e.g. from star-import or NameError bug)
        elif isinstance(node, ast.Name) and node.id in DEPRECATED_NAMES:
            violations.append(
                f"line {node.lineno}: {node.id} — "
                "use theme token instead (e.g. _t.muted / _t.fg / _t.accent)"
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
        print(f"[raw-color-guard] {skipped_count} allowlisted file(s) skipped (migration backlog).")

    if failed:
        print("[raw-color-guard] FAIL — raw color constants used in tool files:")
        for rel, violations in failed:
            for v in violations:
                print(f"  {rel}: {v}")
        print()
        print("  Use theme tokens (_t.muted, _t.fg, _t.accent, _t.bg, _t.status_bg).")
        print("  Add to tools/raw_color_allowlist.txt only for existing backlog.")
        return 1

    total_checked = len(py_files) - skipped_count
    print(f"[raw-color-guard] OK — {total_checked} file(s) clean, {skipped_count} allowlisted.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
