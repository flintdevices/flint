import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest
from pathlib import Path
from PIL import Image

from flint.core.context import FlintContext
from flint.display.config import ScaledDraw
from flint.hal.factory import get_hal
from flint.input.keyboard_input import _PYGAME_KEY_MAP
from flint.ui.nav_stack import NavStack
from pixie.screens.file_browser_screen import FileBrowserScreen
from flint.ui.theme import Theme
from tools.js.js_runner import JsRunnerTool


def test_flint_context_has_nav_field():
    stack = NavStack()
    ctx = FlintContext(hal=get_hal(), nav=stack)
    assert ctx.nav is stack


def test_flint_context_nav_defaults_to_none():
    ctx = FlintContext(hal=get_hal())
    assert ctx.nav is None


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
    assert names == ["..", "alpha", "beta", "foo.js", "zap.js"]


def test_entries_mode_dir_only_dirs(tmp_tree):
    screen, _ = _make_browser(tmp_tree, mode="dir")
    real_entries = [e for e in screen._entries if e.name != ".."]
    assert all(e.is_dir for e in real_entries)
    assert {e.name for e in real_entries} == {"alpha", "beta"}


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


def test_dotdot_entry_absent_at_filesystem_root():
    screen, _ = _make_browser(Path("/"), mode="file")
    names = [e.name for e in screen._entries]
    assert ".." not in names


def test_dotdot_entry_present_at_home(tmp_tree):
    # root=tmp_tree but cwd starts at tmp_tree which is not "/"
    screen, _ = _make_browser(tmp_tree, mode="file", filter=".js")
    names = [e.name for e in screen._entries]
    assert names[0] == ".."


def test_dotdot_entry_present_in_subdir(tmp_tree):
    screen, _ = _make_browser(tmp_tree, mode="file", filter=".js")
    screen.on_key("OK")  # enter alpha/ (index 1, after ..)
    names = [e.name for e in screen._entries]
    assert names[0] == ".."


def test_ok_on_dotdot_goes_up(tmp_tree):
    screen, _ = _make_browser(tmp_tree, mode="file", filter=".js")
    screen.on_key("DOWN")  # move to alpha (index 1)
    screen.on_key("OK")  # enter alpha/
    assert screen._cwd == tmp_tree / "alpha"
    # cursor is at 0 (..) after reload
    screen.on_key("OK")  # press OK on ..
    assert screen._cwd == tmp_tree


def test_dotdot_entry_absent_at_filesystem_root_dir_mode():
    screen, _ = _make_browser(Path("/"), mode="dir")
    names = [e.name for e in screen._entries]
    assert ".." not in names


def test_dotdot_entry_present_at_home_dir_mode(tmp_tree):
    screen, _ = _make_browser(tmp_tree, mode="dir")
    names = [e.name for e in screen._entries]
    assert names[0] == ".."


def test_ok_on_dir_enters_directory(tmp_tree):
    screen, _ = _make_browser(tmp_tree, mode="file", filter=".js")
    # entries: .., alpha/, beta/, foo.js, zap.js — cursor on ..
    assert screen._focus.index == 0
    assert screen._entries[0].name == ".."
    assert screen._entries[1].name == "alpha"
    screen.on_key("DOWN")  # move to alpha
    screen.on_key("OK")
    assert screen._cwd == tmp_tree / "alpha"


def test_ok_on_file_calls_on_select(tmp_tree):
    screen, selected = _make_browser(tmp_tree, mode="file", filter=".js")
    # entries: .., alpha/, beta/, foo.js, zap.js
    screen.on_key("DOWN")  # alpha
    screen.on_key("DOWN")  # beta
    screen.on_key("DOWN")  # foo.js
    screen.on_key("OK")
    assert selected == [tmp_tree / "foo.js"]


def test_back_in_subdir_goes_up(tmp_tree):
    screen, _ = _make_browser(tmp_tree, mode="file")
    screen.on_key("DOWN")  # move to alpha (index 1)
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


def test_key1_in_dir_mode_returns_action(tmp_tree):
    screen, selected = _make_browser(tmp_tree, mode="dir")
    result = screen.on_key("KEY1")
    assert result == "ACTION"
    assert selected == []  # on_select NOT called — caller decides


def test_key1_in_dir_mode_after_entering_subdir_returns_action(tmp_tree):
    screen, selected = _make_browser(tmp_tree, mode="dir")
    screen.on_key("DOWN")  # move to alpha (index 1)
    screen.on_key("OK")  # enter alpha/
    result = screen.on_key("KEY1")
    assert result == "ACTION"
    assert selected == []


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


def test_slot_centers_override_is_forwarded_to_render_action_bar(tmp_tree):
    from unittest.mock import patch
    screen, _ = _make_browser(tmp_tree, mode="file", filter=".js")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    with patch("pixie.screens.file_browser_screen.render_action_bar") as bar:
        screen.render(
            draw, img, Theme(), actions=["Menu"],
            slot_centers=(49, 105, 161, 217), slot_key_labels=("", "", "", ""),
        )
    bar.assert_called_once()
    assert bar.call_args.kwargs["base_centers"] == (49, 105, 161, 217)
    assert bar.call_args.kwargs["key_labels"] == ("", "", "", "")


def test_render_error_state_does_not_raise(tmp_path):
    screen, _ = _make_browser(tmp_path, mode="file")
    screen._error = "Permission denied"
    screen._entries = []
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    screen.render(draw, img, Theme())


def test_js_runner_init_creates_internal_file_browser():
    stack = NavStack()
    ctx = FlintContext(hal=get_hal(), nav=stack)
    tool = JsRunnerTool()
    tool.init(ctx)
    assert stack.depth() == 0, "init() must not push onto the nav stack"
    # js_runner uses lazy browser init — browser is created on first key/render
    browser = tool._get_browser() if hasattr(tool, "_get_browser") else tool._browser
    assert browser is not None
    assert isinstance(browser, FileBrowserScreen)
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
    from pixie.screens import FileBrowserScreen as FBS
    assert FBS is not None


def test_emulator_f_keys_are_not_action_slots():
    """ADR-0022: the emulator mirrors the device — action slots come from the
    bare 4–8 keys via the input filter, never from F1–F5."""
    try:
        import pygame
        for k in (pygame.K_F1, pygame.K_F2, pygame.K_F3, pygame.K_F4, pygame.K_F5):
            assert k not in _PYGAME_KEY_MAP
    except ImportError:
        pytest.skip("pygame not available")


def test_focused_entry_returns_current_entry(tmp_tree):
    screen, _ = _make_browser(tmp_tree)
    entry = screen.focused_entry
    assert entry is not None
    assert entry.name == ".."


def test_focused_entry_returns_none_on_truly_empty_dir(tmp_path):
    from flint.ui.focus import FocusRing as _FocusRing
    screen = FileBrowserScreen(root=Path("/"), title="TEST2")
    screen._entries = []
    screen._focus = _FocusRing(1)
    assert screen.focused_entry is None


def test_key1_returns_action_in_file_mode(tmp_tree):
    screen, _ = _make_browser(tmp_tree, mode="file")
    result = screen.on_key("KEY1")
    assert result == "ACTION"


def test_long_ok_returns_action(tmp_tree):
    screen, _ = _make_browser(tmp_tree, mode="file")
    result = screen.on_key("LONG_OK")
    assert result == "ACTION"


def test_key1_returns_action_in_dir_mode(tmp_tree):
    screen, selected = _make_browser(tmp_tree, mode="dir")
    result = screen.on_key("KEY1")
    assert result == "ACTION"
    assert selected == []  # on_select NOT called — caller decides what to do


def test_render_with_mode_dir_does_not_raise(tmp_tree):
    screen, _ = _make_browser(tmp_tree, mode="dir")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    screen.render(draw, img, Theme())  # must not raise with [DIR] badge


def test_render_split_panel_does_not_raise(tmp_tree):
    """Smoke test: split-panel render with both dirs and files."""
    screen, _ = _make_browser(tmp_tree, mode="file")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    screen.render(draw, img, Theme())


def test_focused_entry_is_first_by_default(tmp_tree):
    screen, _ = _make_browser(tmp_tree, mode="file", filter=".js")
    # entries: .., alpha/, beta/, foo.js, zap.js — focus starts at 0
    assert screen._focus.index == 0
    assert screen.focused_entry is not None
    assert screen.focused_entry.name == ".."


def test_render_info_panel_file_does_not_raise(tmp_tree):
    screen, _ = _make_browser(tmp_tree, mode="file")
    # Navigate to foo.js: entries are .., alpha/, beta/, foo.js, bar.txt, zap.js
    screen.on_key("DOWN")  # alpha
    screen.on_key("DOWN")  # beta
    screen.on_key("DOWN")  # foo.js
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    screen.render(draw, img, Theme())  # must not raise with file focused


def test_render_info_panel_dir_does_not_raise(tmp_tree):
    screen, _ = _make_browser(tmp_tree, mode="file")
    screen.on_key("DOWN")  # move to alpha/
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    screen.render(draw, img, Theme())  # must not raise with dir focused


def test_key2_no_longer_opens_action_menu(tmp_tree):
    """ADR-0022: the action menu lives on slot 1 (KEY1 = physical key 4)."""
    screen = FileBrowserScreen(root=tmp_tree)
    assert screen.on_key("KEY2") != "ACTION"


def test_render_with_actions_draws_action_bar(tmp_tree):
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (320, 170))
    FileBrowserScreen(root=tmp_tree).render(ImageDraw.Draw(img), img, actions=["Actions"])
