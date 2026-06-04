import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest
from pathlib import Path
from PIL import Image

from flint.core.context import FlintContext
from flint.display.config import ScaledDraw
from flint.hal.factory import get_hal
from flint.ui.theme import Theme


def _make_ctx():
    return FlintContext(hal=get_hal())


def _render(tool, ctx=None):
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, Theme())
    return img


def test_tool_has_required_attributes():
    from tools.system.file_manager import FileManagerTool
    t = FileManagerTool()
    assert t.id == "file_manager"
    assert t.name == "File Manager"
    assert t.category == "System"


def test_init_creates_browser(tmp_path):
    from tools.system.file_manager import FileManagerTool, _State
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path  # override root for test isolation
    t.init(ctx)
    assert t._state == _State.BROWSE
    assert t._browser is not None


def test_back_in_browse_returns_back(tmp_path):
    from tools.system.file_manager import FileManagerTool
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    result = t.on_key(ctx, "BACK")
    assert result == "BACK"


def test_render_browse_does_not_raise(tmp_path):
    from tools.system.file_manager import FileManagerTool
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    _render(t, ctx)  # must not raise


def test_deinit_is_idempotent(tmp_path):
    from tools.system.file_manager import FileManagerTool
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.deinit(ctx)
    t.deinit(ctx)  # must not raise


def test_ok_on_file_enters_action_menu(tmp_path):
    from tools.system.file_manager import FileManagerTool, _State
    (tmp_path / "hello.txt").write_text("hi")
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    # navigate to file (it's after ".." in the list)
    t.on_key(ctx, "DOWN")   # move to hello.txt
    t.on_key(ctx, "OK")
    assert t._state == _State.ACTION_MENU


def test_action_signal_enters_action_menu(tmp_path):
    from tools.system.file_manager import FileManagerTool, _State
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "KEY1")
    assert t._state == _State.ACTION_MENU


def test_back_in_action_menu_returns_to_browse(tmp_path):
    from tools.system.file_manager import FileManagerTool, _State
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "KEY1")
    assert t._state == _State.ACTION_MENU
    t.on_key(ctx, "BACK")
    assert t._state == _State.BROWSE


def test_action_menu_for_dir_excludes_open_edit(tmp_path):
    from tools.system.file_manager import FileManagerTool
    (tmp_path / "subdir").mkdir()
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "DOWN")   # focus subdir
    t.on_key(ctx, "KEY1")
    assert "Open/Edit" not in t._action_items


def test_action_menu_for_file_includes_open_edit(tmp_path):
    from tools.system.file_manager import FileManagerTool
    (tmp_path / "hello.txt").write_text("hi")
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "DOWN")   # focus hello.txt
    t.on_key(ctx, "KEY1")
    assert "Open/Edit" in t._action_items


def test_render_action_menu_does_not_raise(tmp_path):
    from tools.system.file_manager import FileManagerTool
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "KEY1")
    _render(t, ctx)  # must not raise
