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
