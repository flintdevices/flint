"""ADR-0034: ~/.flint (via flint.core.paths) is the only canonical on-disk
root flint uses outside its install directory. This guards against the
drift that motivated the ADR: stray `Path.home() / "flint"` (no dot),
`Path.home() / ".config" / "flint"`, `Path.home() / ".local" / "share" /
"flint"`, or hardcoded `/root/loot` appearing again in tools/ or flint/."""
from __future__ import annotations

import re
from pathlib import Path

_REPO_ROOT = Path(__file__).parent.parent
_SCAN_DIRS = (_REPO_ROOT / "tools", _REPO_ROOT / "flint")
_EXEMPT_FILES = {
    _REPO_ROOT / "flint" / "core" / "paths.py",  # the canonical root itself
}
# Pwnagotchi's own on-disk layout is a different application's data, not
# flint's, and is allowed to stay an absolute /root/loot/Pwnagotchi path.
_PWNAGOTCHI_LINE = re.compile(r"Pwnagotchi")

_BANNED_PATTERNS = [
    re.compile(r'Path\.home\(\)\s*/\s*"flint"'),          # ~/flint (no dot)
    re.compile(r'Path\.home\(\)\s*/\s*"\.config"\s*/\s*"flint"'),
    re.compile(r'Path\.home\(\)\s*/\s*"\.local"\s*/\s*"share"\s*/\s*"flint"'),
    re.compile(r'["\']\/root\/loot'),
]


def _violations(path: Path) -> list[str]:
    violations = []
    for lineno, line in enumerate(path.read_text().splitlines(), start=1):
        if _PWNAGOTCHI_LINE.search(line):
            continue
        for pattern in _BANNED_PATTERNS:
            if pattern.search(line):
                violations.append(f"{path}:{lineno}: {line.strip()}")
    return violations


def test_no_stray_flint_directory_conventions():
    violations: list[str] = []
    for scan_dir in _SCAN_DIRS:
        for py_file in scan_dir.rglob("*.py"):
            if py_file in _EXEMPT_FILES:
                continue
            violations.extend(_violations(py_file))
    assert not violations, (
        "Found non-canonical flint directory references outside "
        "flint/core/paths.py (ADR-0034) — use flint_home()/loot_dir() "
        "instead:\n" + "\n".join(violations)
    )
