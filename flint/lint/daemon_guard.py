"""daemon_guard — CI check: threading.Thread() calls in tools/ must use daemon=True.

Non-daemon threads block process exit. All worker threads must be daemon threads.
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).parent.parent.parent
_TOOLS_DIR = _REPO_ROOT / "tools"


def _is_thread_call(node: ast.Call) -> bool:
    """Return True if the call is threading.Thread(...) or Thread(...)."""
    func = node.func
    if isinstance(func, ast.Attribute):
        return func.attr == "Thread"
    if isinstance(func, ast.Name):
        return func.id == "Thread"
    return False


def _has_daemon_true(node: ast.Call) -> bool:
    """Return True if daemon=True is present as a keyword argument."""
    for kw in node.keywords:
        if kw.arg == "daemon" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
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
        if isinstance(node, ast.Call) and _is_thread_call(node):
            if not _has_daemon_true(node):
                violations.append(
                    f"line {node.lineno}: Thread() missing daemon=True — "
                    "non-daemon threads block process exit"
                )
    return violations


def main(tools_dir: Path | None = None) -> int:
    t_dir = tools_dir or _TOOLS_DIR
    py_files = sorted(t_dir.rglob("*.py"))

    failed: list[tuple[str, list[str]]] = []

    for py_file in py_files:
        rel = str(py_file.relative_to(_REPO_ROOT))
        violations = _check_file(py_file)
        if violations:
            failed.append((rel, violations))

    if failed:
        print("[daemon-guard] FAIL — Thread() without daemon=True:")
        for rel, violations in failed:
            for v in violations:
                print(f"  {rel}: {v}")
        print()
        print("  Add daemon=True to every threading.Thread() call.")
        return 1

    print(f"[daemon-guard] OK — {len(py_files)} file(s) clean.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
