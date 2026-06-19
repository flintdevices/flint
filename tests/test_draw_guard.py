"""Tests for flint.lint.draw_guard — draw-guard CI check."""
from __future__ import annotations
from pathlib import Path

from flint.lint.draw_guard import _check_file, main as _guard_main


# ---------------------------------------------------------------------------
# _check_file unit tests
# ---------------------------------------------------------------------------

def test_check_file_clean_returns_empty(tmp_path):
    f = tmp_path / "clean.py"
    f.write_text("class MyTool:\n    pass\n")
    assert _check_file(f) == []


def test_check_file_detects_pil_import(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("from PIL import ImageDraw\n")
    violations = _check_file(f)
    assert any("PIL" in v for v in violations)


def test_check_file_detects_pil_image_import(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("from PIL import Image, ImageDraw\n")
    violations = _check_file(f)
    assert any("PIL" in v for v in violations)


def test_check_file_detects_draw_text(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("def render(self, draw, img):\n    draw.text((0, 0), 'hi')\n")
    violations = _check_file(f)
    assert any("draw.text" in v for v in violations)


def test_check_file_detects_draw_rectangle(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("def render(self, draw, img):\n    draw.rectangle([(0,0),(10,10)])\n")
    violations = _check_file(f)
    assert any("draw.rectangle" in v for v in violations)


def test_check_file_detects_draw_line(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("def render(self, draw, img):\n    draw.line([(0,0),(10,10)])\n")
    violations = _check_file(f)
    assert any("draw.line" in v for v in violations)


def test_check_file_detects_draw_ellipse(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("def render(self, draw, img):\n    draw.ellipse([(0,0),(10,10)])\n")
    violations = _check_file(f)
    assert any("draw.ellipse" in v for v in violations)


def test_check_file_detects_draw_polygon(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("def render(self, draw, img):\n    draw.polygon([(0,0),(10,10),(5,20)])\n")
    violations = _check_file(f)
    assert any("draw.polygon" in v for v in violations)


def test_check_file_ignores_other_draw_methods(tmp_path):
    """draw.flush() or draw.save() should not trigger violations."""
    f = tmp_path / "ok.py"
    f.write_text("def render(self, draw, img):\n    draw.flush()\n    draw.save()\n")
    assert _check_file(f) == []


def test_check_file_violation_includes_line_number(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("x = 1\ndraw.text((0,0), 'hi')\n")
    violations = _check_file(f)
    assert any("line 2" in v for v in violations)


def test_check_file_syntax_error_returns_empty(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("def broken(\n")
    assert _check_file(f) == []


# ---------------------------------------------------------------------------
# Integration: main() runs against the real repo and passes in allowlist mode
# ---------------------------------------------------------------------------

def test_guard_passes_on_real_repo():
    """The real repo in allowlist mode must exit 0 (all violators are listed)."""
    rc = _guard_main()
    assert rc == 0, (
        "draw-guard failed on the real repo — a new tool was added with direct PIL "
        "usage without updating tools/draw_guard_allowlist.txt"
    )
