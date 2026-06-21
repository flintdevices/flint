"""Tests for flint.lint.daemon_guard — daemon-guard CI check."""
from __future__ import annotations

from flint.lint.daemon_guard import _check_file, main as _guard_main


def test_check_file_clean_with_daemon_kwarg(tmp_path):
    f = tmp_path / "clean.py"
    f.write_text(
        "import threading\n"
        "threading.Thread(target=fn, daemon=True).start()\n"
    )
    assert _check_file(f) == []


def test_check_file_detects_missing_daemon(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text(
        "import threading\n"
        "threading.Thread(target=fn).start()\n"
    )
    violations = _check_file(f)
    assert any("daemon" in v for v in violations)


def test_check_file_detects_daemon_false(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text(
        "import threading\n"
        "threading.Thread(target=fn, daemon=False).start()\n"
    )
    violations = _check_file(f)
    assert any("daemon" in v for v in violations)


def test_check_file_clean_thread_class_daemon_kwarg(tmp_path):
    """Thread() imported directly — still valid if daemon=True."""
    f = tmp_path / "clean.py"
    f.write_text(
        "from threading import Thread\n"
        "Thread(target=fn, daemon=True).start()\n"
    )
    assert _check_file(f) == []


def test_check_file_detects_thread_class_missing_daemon(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text(
        "from threading import Thread\n"
        "Thread(target=fn).start()\n"
    )
    violations = _check_file(f)
    assert any("daemon" in v for v in violations)


def test_check_file_includes_line_number(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text(
        "import threading\n"
        "x = 1\n"
        "threading.Thread(target=fn).start()\n"
    )
    violations = _check_file(f)
    assert any("line 3" in v for v in violations)


def test_check_file_no_thread_returns_empty(tmp_path):
    f = tmp_path / "clean.py"
    f.write_text("def do_work(): pass\n")
    assert _check_file(f) == []


def test_check_file_syntax_error_returns_empty(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("def broken(\n")
    assert _check_file(f) == []


def test_guard_passes_on_real_repo():
    """All Thread() calls in the real repo must use daemon=True."""
    rc = _guard_main()
    assert rc == 0, (
        "daemon-guard failed — a threading.Thread() was created without daemon=True. "
        "Non-daemon threads block process exit."
    )
