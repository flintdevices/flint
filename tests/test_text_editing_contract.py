"""Contract: a tool that hosts a free-text field must report is_text_editing.

The input filter (flint/input/cardputer_nav_filter.py) turns f/x/z/c into
arrows, 4–8 into action slots and h into Help whenever the active screen is
*not* editing text (ADR-0022). A tool that builds a StringEditor/TextInput but
never reports ``is_text_editing() == True`` would have those characters
silently stolen from its text field.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
_TEXT_WIDGETS = {"StringEditor", "TextInput"}
# Bases that implement is_text_editing for their subclasses.
_BASES_WITH_PREDICATE = {"ShellTool", "FormScreenBase", "HwSettingsBase", "ParamScreen"}


def _tool_classes():
    for path in sorted((_ROOT / "tools").rglob("*.py")):
        tree = ast.parse(path.read_text(), filename=str(path))
        for cls in (n for n in tree.body if isinstance(n, ast.ClassDef)):
            builds_text = any(
                isinstance(n, ast.Call)
                and getattr(n.func, "id", getattr(n.func, "attr", None)) in _TEXT_WIDGETS
                for n in ast.walk(cls)
            )
            if builds_text:
                yield path.relative_to(_ROOT), cls


_CASES = list(_tool_classes())


def test_scanner_finds_text_tools():
    assert len(_CASES) >= 5


@pytest.mark.parametrize("path,cls", _CASES, ids=[f"{p}:{c.name}" for p, c in _CASES])
def test_text_tool_reports_is_text_editing(path, cls):
    has_method = any(
        isinstance(n, ast.FunctionDef) and n.name == "is_text_editing" for n in cls.body
    )
    bases = {getattr(b, "id", getattr(b, "attr", "")) for b in cls.bases}
    assert has_method or bases & _BASES_WITH_PREDICATE, (
        f"{path}:{cls.name} builds a text field but does not implement "
        "is_text_editing() — typed f/x/z/c, 4–8 and h would be remapped"
    )


def test_subghz_name_screen_reports_editing(tmp_path):
    from tools.rf import subghz
    from tools.rf._sublibrary import SubLibrary
    tool = subghz.SubGhzTool(library=SubLibrary(tmp_path))
    assert tool.is_text_editing(None) is False
    tool._screen = subghz._NAME
    assert tool.is_text_editing(None) is True


def test_ir_name_screens_report_editing():
    from tools.ir import ir_remote
    tool = ir_remote.IrRemoteTool() if hasattr(ir_remote, "IrRemoteTool") else None
    if tool is None:
        pytest.skip("IR tool class not found")
    for screen in (ir_remote._NAME_REMOTE, ir_remote._NAME_BUTTON):
        tool._screen = screen
        assert tool.is_text_editing(None) is True
