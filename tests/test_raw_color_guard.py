"""Tests for flint.lint.raw_color_guard — raw-color-guard CI check."""
from __future__ import annotations

from flint.lint.raw_color_guard import _check_file, main as _guard_main


def test_check_file_clean_returns_empty(tmp_path):
    f = tmp_path / "clean.py"
    f.write_text(
        "from flint.ui.theme import Theme\n"
        "def render(self, draw, img, theme=None):\n"
        "    _t = theme or Theme()\n"
        "    draw.rectangle([(0,0),(10,10)], fill=_t.bg)\n"
    )
    assert _check_file(f) == []


def test_check_file_detects_text_muted_import(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("from flint.display.theme import TEXT_MUTED\n")
    violations = _check_file(f)
    assert any("TEXT_MUTED" in v for v in violations)


def test_check_file_detects_text_primary_import(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("from flint.display.theme import TEXT_PRIMARY\n")
    violations = _check_file(f)
    assert any("TEXT_PRIMARY" in v for v in violations)


def test_check_file_detects_cyan500_import(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("from flint.display.theme import CYAN_500\n")
    violations = _check_file(f)
    assert any("CYAN_500" in v for v in violations)


def test_check_file_detects_stone700_import(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("from pixie.tokens import STONE_700\n")
    violations = _check_file(f)
    assert any("STONE_700" in v for v in violations)


def test_check_file_detects_name_usage(tmp_path):
    """TEXT_MUTED used without an explicit import (e.g. star-import or NameError bug)."""
    f = tmp_path / "bad.py"
    f.write_text("c.text((0, 0), 'hi', fill=TEXT_MUTED)\n")
    violations = _check_file(f)
    assert any("TEXT_MUTED" in v for v in violations)


def test_check_file_allows_success_warning_error_info(tmp_path):
    f = tmp_path / "ok.py"
    f.write_text(
        "from flint.display.theme import SUCCESS, WARNING, ERROR, INFO\n"
        "fill = SUCCESS\n"
    )
    assert _check_file(f) == []


def test_check_file_allows_bg_elevated(tmp_path):
    f = tmp_path / "ok.py"
    f.write_text("from pixie.tokens import BG_ELEVATED\nfill = BG_ELEVATED\n")
    assert _check_file(f) == []


def test_check_file_detects_bg_secondary(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("from flint.display.theme import BG_SECONDARY\n")
    violations = _check_file(f)
    assert any("BG_SECONDARY" in v for v in violations)


def test_check_file_detects_void(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("from pixie.tokens import VOID\n")
    violations = _check_file(f)
    assert any("VOID" in v for v in violations)


def test_check_file_detects_text_size(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("from flint.display.theme import TEXT_SIZE\n")
    violations = _check_file(f)
    assert any("TEXT_SIZE" in v for v in violations)


def test_check_file_includes_line_number(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("x = 1\nfrom flint.display.theme import TEXT_MUTED\n")
    violations = _check_file(f)
    assert any("line 2" in v for v in violations)


def test_check_file_syntax_error_returns_empty(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("def broken(\n")
    assert _check_file(f) == []


def test_guard_passes_on_real_repo():
    """Real repo in allowlist mode must exit 0."""
    rc = _guard_main()
    assert rc == 0, (
        "raw-color-guard failed — a tool uses raw color constants instead of theme tokens. "
        "Use _t.muted / _t.fg / _t.accent etc., or add to tools/raw_color_allowlist.txt."
    )
