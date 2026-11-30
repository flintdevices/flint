"""CI guard: every tool's render_action_bar call must pass the board's slot
geometry, not rely on the (Cardputer-only) default (ADR-0022 Flipper One
follow-up). Missing base_centers/key_labels means that tool's action bar
would render with Cardputer's hard-coded geometry and digit prefix on every
board, including ones without a number row.
"""
from __future__ import annotations

import ast
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_DIRS = ("tools",)


def _direct_calls():
    """Yield (path, line) for every direct ``render_action_bar(...)`` call in
    tools/ (not the pixie screens that wrap it — those are checked by their
    own dedicated tests, e.g. test_list_menu_screen.py)."""
    for d in _DIRS:
        for path in (_ROOT / d).rglob("*.py"):
            if "tests" in path.parts:
                continue
            tree = ast.parse(path.read_text(), filename=str(path))
            rel = path.relative_to(_ROOT)
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id == "render_action_bar"
                ):
                    yield rel, node.lineno, {kw.arg for kw in node.keywords}


def test_scanner_finds_calls():
    assert list(_direct_calls()), "no render_action_bar calls found in tools/ — scanner broken?"


def test_every_tool_call_passes_base_centers():
    missing = [
        f"{p}:{ln}"
        for p, ln, kwargs in _direct_calls()
        if "base_centers" not in kwargs
    ]
    assert not missing, f"render_action_bar call(s) missing base_centers=: {missing}"


def test_every_tool_call_passes_key_labels():
    missing = [
        f"{p}:{ln}"
        for p, ln, kwargs in _direct_calls()
        if "key_labels" not in kwargs
    ]
    assert not missing, f"render_action_bar call(s) missing key_labels=: {missing}"
