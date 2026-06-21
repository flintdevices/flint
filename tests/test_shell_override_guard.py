"""Tests for flint.lint.shell_override_guard — shell-override-guard CI check."""
from __future__ import annotations

from flint.lint.shell_override_guard import _check_file, main as _guard_main


def test_check_file_clean_returns_empty(tmp_path):
    f = tmp_path / "clean.py"
    f.write_text(
        "from flint.shell.shell_tool import ShellTool\n"
        "class MyTool(ShellTool):\n"
        "    def _build_argv(self): return []\n"
    )
    assert _check_file(f) == []


def test_check_file_detects_start_run_in_shelltool_subclass(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text(
        "from flint.shell.shell_tool import ShellTool\n"
        "class MyTool(ShellTool):\n"
        "    def _start_run(self): pass\n"
    )
    violations = _check_file(f)
    assert any("_start_run" in v for v in violations)


def test_check_file_includes_line_number(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text(
        "class MyTool(ShellTool):\n"
        "    def _start_run(self): pass\n"
    )
    violations = _check_file(f)
    assert any("line 2" in v for v in violations)


def test_check_file_ignores_non_shelltool_classes(tmp_path):
    f = tmp_path / "ok.py"
    f.write_text(
        "class MyTool(SomethingElse):\n"
        "    def _start_run(self): pass\n"
    )
    assert _check_file(f) == []


def test_check_file_detects_outputscreen_subclass(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text(
        "class MyTool(OutputScreen):\n"
        "    def _start_run(self): pass\n"
    )
    violations = _check_file(f)
    assert any("_start_run" in v for v in violations)


def test_check_file_detects_richoutputscreen_subclass(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text(
        "class MyTool(RichOutputScreen):\n"
        "    def _start_run(self): pass\n"
    )
    violations = _check_file(f)
    assert any("_start_run" in v for v in violations)


def test_check_file_no_start_run_returns_empty(tmp_path):
    f = tmp_path / "ok.py"
    f.write_text(
        "class MyTool(ShellTool):\n"
        "    def init(self, ctx): pass\n"
        "    def deinit(self, ctx): pass\n"
    )
    assert _check_file(f) == []


def test_check_file_syntax_error_returns_empty(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("def broken(\n")
    assert _check_file(f) == []


def test_guard_passes_on_real_repo():
    """Real repo in allowlist mode must exit 0."""
    rc = _guard_main()
    assert rc == 0, (
        "shell-override-guard failed — a ShellTool subclass overrides _start_run "
        "without being in tools/shell_override_allowlist.txt"
    )
