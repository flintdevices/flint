"""draw_guard — CI check: tools/ must not import PIL or call draw.* directly.

Files listed in tools/draw_guard_allowlist.txt are exempted (migration backlog
for #182). A file NOT in the allowlist that contains violations causes exit 1.
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path
from typing import Any

DRAW_METHODS: frozenset[str] = frozenset({"text", "rectangle", "line", "ellipse", "polygon"})

_REPO_ROOT = Path(__file__).parent.parent.parent
_TOOLS_DIR = _REPO_ROOT / "tools"
_ALLOWLIST_FILE = _TOOLS_DIR / "draw_guard_allowlist.txt"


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
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "PIL" or alias.name.startswith("PIL."):
                    violations.append(f"line {node.lineno}: import {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if mod == "PIL" or mod.startswith("PIL."):
                violations.append(f"line {node.lineno}: from {mod} import ...")
        elif isinstance(node, ast.Call):
            func = node.func
            if (
                isinstance(func, ast.Attribute)
                and isinstance(func.value, ast.Name)
                and func.value.id == "draw"
                and func.attr in DRAW_METHODS
            ):
                violations.append(f"line {node.lineno}: draw.{func.attr}()")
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
        print(f"[draw-guard] {skipped_count} allowlisted file(s) skipped (migration backlog for #182).")

    if failed:
        print("[draw-guard] FAIL — direct PIL/draw usage outside Canvas in non-allowlisted files:")
        for rel, violations in failed:
            for v in violations:
                print(f"  {rel}: {v}")
        print()
        print("  New tools must use Canvas — do not add them to the allowlist.")
        print("  Only add to tools/draw_guard_allowlist.txt if migrating in #182.")
        return 1

    total_checked = len(py_files) - skipped_count
    print(f"[draw-guard] OK — {total_checked} file(s) clean, {skipped_count} allowlisted.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
