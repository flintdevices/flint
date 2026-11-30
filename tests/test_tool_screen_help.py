from __future__ import annotations

import os
os.environ["FLINT_MOCK_HAL"] = "1"

from unittest.mock import MagicMock
from PIL import Image
from flint.display.config import ScaledDraw
from flint.ui.tool_screen import ToolScreen
from flint.ui.theme import Theme
from flint.core.context import FlintContext
from flint.hal.factory import get_hal


def _ctx():
    return FlintContext(hal=get_hal())


def _tool(name="MyTool", tool_id="my_tool", help_text=None, help_painter=None):
    t = MagicMock()
    t.id = tool_id
    t.name = name
    t.help_text = help_text
    t.help_painter = help_painter
    return t


def _img():
    img = Image.new("RGB", (320, 170))
    return img, ScaledDraw(img)


# --- HELP (the `h` key, ADR-0022) is consumed and never reaches the tool ---

def test_help_not_forwarded_to_tool():
    tool = _tool(help_text="# MyTool\nDoes stuff.")
    screen = ToolScreen(tool, _ctx())
    screen.on_key("HELP")
    # on_key of the tool must NOT have been called with "HELP"
    for call in tool.on_key.call_args_list:
        assert call.args[1] != "HELP", "HELP must not reach tool"


def test_help_opens_help_panel_when_help_text_present():
    tool = _tool(help_text="# MyTool\nDoes stuff.")
    screen = ToolScreen(tool, _ctx())
    screen.on_key("HELP")
    assert screen._help_panel is not None
    assert screen._help_panel.active


def test_help_opens_help_panel_when_help_painter_present():
    def painter(draw, img, rect): return None
    tool = _tool(help_painter=painter)
    screen = ToolScreen(tool, _ctx())
    screen.on_key("HELP")
    assert screen._help_panel is not None


def test_help_silent_when_no_help():
    tool = _tool()
    tool.help_text = None
    tool.help_painter = None
    screen = ToolScreen(tool, _ctx())
    screen.on_key("HELP")  # must not raise
    assert screen._help_panel is None


# --- Keys routed to panel when active ---

def test_back_routed_to_panel_when_active():
    tool = _tool(help_text="# T\nBody.")
    screen = ToolScreen(tool, _ctx())
    screen.on_key("HELP")
    assert screen._help_panel.active
    screen.on_key("BACK")
    assert not screen._help_panel.active


def test_back_not_forwarded_to_tool_when_panel_active():
    tool = _tool(help_text="# T\nBody.")
    screen = ToolScreen(tool, _ctx())
    screen.on_key("HELP")
    tool.on_key.reset_mock()
    screen.on_key("BACK")
    tool.on_key.assert_not_called()


def test_ok_forwarded_to_tool_when_panel_inactive():
    tool = _tool(help_text="# T\nBody.")
    tool.on_key.return_value = None
    screen = ToolScreen(tool, _ctx())
    # panel not open
    screen.on_key("OK")
    tool.on_key.assert_called_once()


# --- help_painter takes precedence over help_text ---

def test_help_painter_used_when_both_present():
    painter_calls = []
    def painter(draw, img, rect):
        painter_calls.append(True)
        return None

    tool = _tool(help_text="# Fallback", help_painter=painter)
    screen = ToolScreen(tool, _ctx())
    screen.on_key("HELP")
    img, draw = _img()
    screen.render(draw, img, Theme())
    assert len(painter_calls) > 0


# --- Render with open panel does not crash ---

def test_render_with_open_panel_does_not_crash():
    tool = _tool(help_text="# MyTool\nLine 1.\nLine 2.\n# Controls\nOK Start\nBACK Exit")
    screen = ToolScreen(tool, _ctx())
    screen.on_key("HELP")
    img, draw = _img()
    screen.render(draw, img, Theme())  # must not raise


# --- ADR-0022 ---------------------------------------------------------------

def test_f1_still_opens_help_as_alias():
    """fn+1 (F1) is not an action slot any more; it stays a harmless Help alias."""
    tool = _tool(help_text="Some help")
    screen = ToolScreen(tool, _ctx())
    screen.on_key("F1")
    assert screen._help_panel is not None and screen._help_panel.active


def test_key1_is_an_action_slot_forwarded_to_tool():
    """KEY1 is physical key 4 (slot 1) — it must reach the tool, not open help."""
    tool = _tool(help_text="Some help")
    screen = ToolScreen(tool, _ctx())
    screen.on_key("KEY1")
    assert screen._help_panel is None
    tool.on_key.assert_called_once()
    assert tool.on_key.call_args.args[1] == "KEY1"


def test_has_help_reflects_help_text_and_panel_state():
    screen = ToolScreen(_tool(help_text="x"), _ctx())
    assert screen.has_help is True
    screen.on_key("HELP")
    assert screen.has_help is False   # marker hidden while the panel is open


def test_has_help_false_without_help():
    screen = ToolScreen(_tool(), _ctx())
    assert screen.has_help is False


def test_render_does_not_inject_help_into_footer():
    """Help no longer takes a footer slot — tools get all 4 hint slots."""
    from pixie import key_hints
    assert not hasattr(key_hints, "set_extra_hints")
