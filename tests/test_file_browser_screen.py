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


def test_ok_on_dir_enters_directory(tmp_tree):
    screen, _ = _make_browser(tmp_tree, mode="file", filter=".js")
    # entries: alpha/, beta/, foo.js, zap.js — cursor on alpha
    assert screen._focus.index == 0
    assert screen._entries[0].name == "alpha"
    screen.on_key("OK")
    assert screen._cwd == tmp_tree / "alpha"


def test_ok_on_file_calls_on_select(tmp_tree):
    screen, selected = _make_browser(tmp_tree, mode="file", filter=".js")
    # move cursor to foo.js (index 2)
    screen.on_key("DOWN")  # beta
    screen.on_key("DOWN")  # foo.js
    screen.on_key("OK")
    assert selected == [tmp_tree / "foo.js"]


def test_back_in_subdir_goes_up(tmp_tree):
    screen, _ = _make_browser(tmp_tree, mode="file")
    screen.on_key("OK")  # enter alpha/
    assert screen._cwd == tmp_tree / "alpha"
    screen.on_key("BACK")
    assert screen._cwd == tmp_tree


def test_back_at_root_returns_back_signal(tmp_tree):
    screen, _ = _make_browser(tmp_tree, mode="file")
    result = screen.on_key("BACK")
    assert result == "BACK"


def test_down_moves_cursor(tmp_tree):
    screen, _ = _make_browser(tmp_tree, mode="file", filter=".js")
    assert screen._focus.index == 0
    screen.on_key("DOWN")
    assert screen._focus.index == 1


def test_up_moves_cursor(tmp_tree):
    screen, _ = _make_browser(tmp_tree, mode="file", filter=".js")
    screen.on_key("DOWN")
    screen.on_key("UP")
    assert screen._focus.index == 0


def test_key1_in_dir_mode_selects_cwd(tmp_tree):
    screen, selected = _make_browser(tmp_tree, mode="dir")
    screen.on_key("KEY1")
    assert selected == [tmp_tree]


def test_key1_in_dir_mode_after_entering_subdir(tmp_tree):
    screen, selected = _make_browser(tmp_tree, mode="dir")
    screen.on_key("OK")  # enter alpha/
    screen.on_key("KEY1")
    assert selected == [tmp_tree / "alpha"]


from PIL import Image
from flint.display.config import ScaledDraw
from flint.ui.theme import Theme


def test_render_does_not_raise(tmp_tree):
    screen, _ = _make_browser(tmp_tree, mode="file", filter=".js")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    theme = Theme()
    screen.render(draw, img, theme)  # must not raise


def test_render_empty_dir_does_not_raise(tmp_path):
    screen, _ = _make_browser(tmp_path, mode="file")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    screen.render(draw, img, Theme())


def test_render_error_state_does_not_raise(tmp_path):
    screen, _ = _make_browser(tmp_path, mode="file")
    screen._error = "Permission denied"
    screen._entries = []
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    screen.render(draw, img, Theme())


from flint.ui.nav_stack import NavStack
from tools.js.js_runner import JsRunnerTool


def test_js_runner_init_pushes_file_browser_screen():
    stack = NavStack()
    ctx = FlintContext(hal=get_hal(), nav=stack)
    tool = JsRunnerTool()
    tool.init(ctx)
    assert stack.depth() == 1
    assert isinstance(stack.top(), FileBrowserScreen)
    tool.deinit(ctx)


def test_js_runner_render_output_does_not_raise():
    stack = NavStack()
    ctx = FlintContext(hal=get_hal(), nav=stack)
    tool = JsRunnerTool()
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_file_browser_screen_importable_from_screens():
    from flint.ui.screens import FileBrowserScreen as FBS
    assert FBS is not None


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
