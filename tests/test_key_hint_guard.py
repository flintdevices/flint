"""Tests for flint.lint.key_hint_guard — key-hint-guard CI check."""
from __future__ import annotations

from flint.lint.key_hint_guard import _check_file, main as _guard_main


def test_check_file_clean_returns_empty(tmp_path):
    f = tmp_path / "clean.py"
    f.write_text(
        "def render(self, draw, img):\n"
        '    render_key_hints(draw, img, [("OK", "Run"), ("BACK", "Exit")])\n'
    )
    assert _check_file(f) == []


def test_check_file_detects_key1_in_string(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text('render_key_hints(draw, img, [("KEY1", "Run")])\n')
    violations = _check_file(f)
    assert any("KEY1" in v for v in violations)


def test_check_file_detects_key2(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text('x = "KEY2"\n')
    violations = _check_file(f)
    assert any("KEY2" in v for v in violations)


def test_check_file_detects_key3_to_key5(tmp_path):
    for n in (3, 4, 5):
        f = tmp_path / f"bad{n}.py"
        f.write_text(f'x = "KEY{n}"\n')
        violations = _check_file(f)
        assert any(f"KEY{n}" in v for v in violations), f"KEY{n} not detected"


def test_check_file_ignores_key_without_digit(tmp_path):
    f = tmp_path / "ok.py"
    f.write_text('x = "KEY"\n')
    assert _check_file(f) == []


def test_check_file_ignores_key6_and_above(tmp_path):
    f = tmp_path / "ok.py"
    f.write_text('x = "KEY6"\n')
    assert _check_file(f) == []


def test_check_file_ignores_key10(tmp_path):
    """KEY10 contains KEY1 but the 1 is followed by 0 — not a violation."""
    f = tmp_path / "ok.py"
    f.write_text('x = "KEY10"\n')
    assert _check_file(f) == []


def test_check_file_detects_key_in_longer_string(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text('x = "[KEY3] Scan"\n')
    violations = _check_file(f)
    assert any("KEY3" in v for v in violations)


def test_check_file_includes_line_number(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text('x = 1\ny = "KEY1"\n')
    violations = _check_file(f)
    assert any("line 2" in v for v in violations)


def test_check_file_syntax_error_returns_empty(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("def broken(\n")
    assert _check_file(f) == []


def test_guard_passes_on_real_repo():
    """Real repo must have zero KEY1–KEY5 hint labels."""
    rc = _guard_main()
    assert rc == 0, (
        "key-hint-guard failed — a tool uses KEY1…KEY5 as a display label. "
        "Use TAB / F1–F4 instead."
    )
