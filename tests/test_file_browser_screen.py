import os
os.environ["FLINT_MOCK_HAL"] = "1"

from flint.core.context import FlintContext
from flint.hal.factory import get_hal
from flint.ui.nav_stack import NavStack


def test_flint_context_has_nav_field():
    stack = NavStack()
    ctx = FlintContext(hal=get_hal(), nav=stack)
    assert ctx.nav is stack


def test_flint_context_nav_defaults_to_none():
    ctx = FlintContext(hal=get_hal())
    assert ctx.nav is None


import pytest
from pathlib import Path
from flint.ui.screens.file_browser_screen import FileBrowserScreen
from flint.input.keyboard_input import _PYGAME_KEY_MAP


@pytest.fixture
def tmp_tree(tmp_path):
    (tmp_path / "alpha").mkdir()
    (tmp_path / "beta").mkdir()
    (tmp_path / "foo.js").write_text("// foo")
    (tmp_path / "bar.txt").write_text("bar")
    (tmp_path / "zap.js").write_text("// zap")
    return tmp_path


def _make_browser(root, mode="file", filter=None, title="FILES"):
    selected = []
    screen = FileBrowserScreen(
        root=root,
        on_select=selected.append,
        mode=mode,
        filter=filter,
        title=title,
    )
    return screen, selected


def test_entries_dirs_first_then_filtered_files(tmp_tree):
    screen, _ = _make_browser(tmp_tree, mode="file", filter=".js")
    names = [e.name for e in screen._entries]
    assert names == ["alpha", "beta", "foo.js", "zap.js"]


def test_entries_mode_dir_only_dirs(tmp_tree):
    screen, _ = _make_browser(tmp_tree, mode="dir")
    assert all(e.is_dir for e in screen._entries)
    assert {e.name for e in screen._entries} == {"alpha", "beta"}


def test_entries_filter_none_shows_all_files(tmp_tree):
    screen, _ = _make_browser(tmp_tree, mode="file", filter=None)
    names = [e.name for e in screen._entries]
    assert "bar.txt" in names
    assert "foo.js" in names


def test_entries_permission_error_sets_error(tmp_path):
    screen, _ = _make_browser(tmp_path, mode="file")
    screen._cwd = Path("/root/nonexistent_dir_xyz")
    screen._load_entries()
    assert screen._error is not None
    assert screen._entries == []


def test_f1_maps_to_key1():
    try:
        import pygame
        assert _PYGAME_KEY_MAP[pygame.K_F1] == "KEY1"
        assert _PYGAME_KEY_MAP[pygame.K_F2] == "KEY2"
        assert _PYGAME_KEY_MAP[pygame.K_F3] == "KEY3"
        assert _PYGAME_KEY_MAP[pygame.K_F4] == "KEY4"
        assert _PYGAME_KEY_MAP[pygame.K_F5] == "KEY5"
    except ImportError:
        import pytest
        pytest.skip("pygame not available")
