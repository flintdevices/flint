"""shell_override_guard — CI check: ShellTool subclasses must not override _start_run.

Per ADR-0011, subclasses must override _build_argv instead.
Files in tools/shell_override_allowlist.txt are exempted (migration backlog).
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

_SHELL_BASE_NAMES: frozenset[str] = frozenset({"ShellTool", "OutputScreen", "RichOutputScreen"})

_REPO_ROOT = Path(__file__).parent.parent.parent
_TOOLS_DIR = _REPO_ROOT / "tools"
_ALLOWLIST_FILE = _TOOLS_DIR / "shell_override_allowlist.txt"


def _load_allowlist(allowlist_file: Path | None = None) -> frozenset[str]:
    path = allowlist_file or _ALLOWLIST_FILE
    if not path.exists():
        return frozenset()
    lines = path.read_text().splitlines()
    return frozenset(line.strip() for line in lines if line.strip() and not line.startswith("#"))


def _is_shell_subclass(class_def: ast.ClassDef) -> bool:
    for base in class_def.bases:
        name = None
        if isinstance(base, ast.Name):
            name = base.id
        elif isinstance(base, ast.Attribute):
            name = base.attr
        if name in _SHELL_BASE_NAMES:
            return True
    return False


def _check_file(path: Path) -> list[str]:
    """Return violation strings for a single file. Empty list = clean."""
    try:
        tree = ast.parse(path.read_text(), filename=str(path))
    except SyntaxError:
        return []

    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        if not _is_shell_subclass(node):
            continue
        for item in node.body:
            if isinstance(item, ast.FunctionDef) and item.name == "_start_run":
                violations.append(
                    f"line {item.lineno}: {node.name}._start_run() — "
                    "override _build_argv instead (ADR-0011)"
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
        print(f"[shell-override-guard] {skipped_count} allowlisted file(s) skipped (migration backlog).")

    if failed:
        print("[shell-override-guard] FAIL — ShellTool subclasses overriding _start_run:")
        for rel, violations in failed:
            for v in violations:
                print(f"  {rel}: {v}")
        print()
        print("  Override _build_argv instead. Add to tools/shell_override_allowlist.txt only for existing backlog.")
        return 1

    total_checked = len(py_files) - skipped_count
    print(f"[shell-override-guard] OK — {total_checked} file(s) clean, {skipped_count} allowlisted.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
